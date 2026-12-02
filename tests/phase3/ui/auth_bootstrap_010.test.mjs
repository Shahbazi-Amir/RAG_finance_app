import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,rm,readdir,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {randomBytes,randomUUID} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {saveInit,findInitForState,claimInit,readInit,digest,fresh,
  writePending,activate,getActive,revokeAlias} from '../../../apps/web/src/auth/server/initial-store.ts';
import {csrf,mutationAllowed,secureBrowser,INIT,SESSION,cookie,
  appendCookie} from '../../../apps/web/src/auth/server/initial-browser.ts';
import {keycloakLogoutUrl} from '../../../apps/web/app/api/auth/logout/keycloak-cookies.ts';

const dir=await mkdtemp(join(tmpdir(),'auth-ui-ci-'));
process.env.CI='true';
process.env.AUTH_CI_SHARED_STORE_DIR=dir;
process.env.AUTH_CI_ALIAS_AES_KEY=randomBytes(32).toString('base64url');
process.env.AUTH_CI_CSRF_SECRET=randomBytes(32).toString('base64url');
process.env.AUTH_CI_PUBLIC_ORIGIN='https://127.0.0.1:3443';
process.env.AUTH_CI_PROXY_SECRET=randomBytes(32).toString('base64url');
test.after(async()=>{await rm(dir,{recursive:true,force:true});});
const root=process.cwd().endsWith('/apps/web')?join(process.cwd(),'../..'):process.cwd();

test('three independent browser aliases retain their own CSRF and verifier',async()=>{
  const devices=await Promise.all(Array.from({length:3},async()=>{
    const alias=fresh(),sessionVerifier=fresh(),receiptId=randomUUID();
    await writePending(alias,{attemptId:randomUUID(),receiptId,
      ownerId:'synthetic_owner_A',epoch:0,generation:0,sessionVerifier});
    assert.ok(await activate(alias,receiptId));
    return {alias,sessionVerifier};
  }));
  assert.equal(new Set(devices.map(x=>csrf(x.alias))).size,3);
  for(const device of devices)
    assert.ok((await getActive(device.alias))?.sessionVerifier===device.sessionVerifier);
  await revokeAlias(devices[0].alias);
  assert.equal(await getActive(devices[0].alias),null);
  for(const device of devices.slice(1))assert.ok(await getActive(device.alias));
});

test('RP initiated logout uses only public client, callback and state',()=>{
  const url=keycloakLogoutUrl('https://idp.example.invalid','https://app.example.invalid');
  assert.equal(url.origin,'https://idp.example.invalid');
  assert.equal(url.pathname,'/realms/finance-staging/protocol/openid-connect/logout');
  assert.deepEqual(Object.fromEntries(url.searchParams),{
    client_id:'rag-finance-web',post_logout_redirect_uri:'https://app.example.invalid/api/auth/callback',
    state:'logged_out',
  });
});

test('UIAUTH01: START state and initiator persist across process and one callback claim',async()=>{
  const attemptId=randomUUID(),bffAttemptId=randomUUID(),state=fresh(),init=fresh();
  await saveInit({attemptId,bffAttemptId,initiatorHash:digest(init),
    stateHash:digest(state),created:Date.now(),status:'INITIATED'});
  const row=await findInitForState(state);
  assert.equal(row?.attemptId,attemptId);
  assert.equal(row?.initiatorHash,digest(init));
  assert.equal(await findInitForState(fresh()),null);
  const child=spawnSync(process.execPath,['--experimental-strip-types','--input-type=module',
    '-e',"import {findInitForState} from './apps/web/src/auth/server/initial-store.ts';console.log((await findInitForState(process.argv[1]))?.attemptId??'NONE')",'--',state],
    {cwd:root,encoding:'utf8',env:process.env});
  assert.equal(child.status,0,child.stderr);
  assert.ok(child.stdout.includes(attemptId),'separate worker reads durable init');
  assert.equal(await claimInit(attemptId),true);
  assert.equal(await claimInit(attemptId),false);
  assert.equal((await readInit(attemptId))?.attemptId,attemptId);
});

test('UIAUTH02: encrypted alias NOT_SERVE until ACK, then shared across worker',async()=>{
  // Deterministic negative-leading value catches Node -e option parsing.
  const alias='-'+fresh().slice(1),secret=fresh(),receiptId=randomUUID();
  assert.ok(alias.startsWith('-'));
  const checksum=await writePending(alias,{attemptId:randomUUID(),receiptId,
    ownerId:'synthetic_owner_A',epoch:0,generation:0,sessionVerifier:secret});
  assert.equal(checksum,digest(alias));
  assert.equal(await getActive(alias),null,'not serve before ACK');
  const files=await readdir(dir);
  const aliasFile=files.find(x=>x.startsWith('alias-'));
  assert.ok(aliasFile);
  const record=await readFile(join(dir,aliasFile),'utf8');
  assert.ok(!record.includes(secret),'verifier encrypted at rest');
  assert.ok(!record.includes(alias),'alias hashed in filename');
  assert.equal(await activate(alias,randomUUID()),false);
  assert.equal(await activate(alias,receiptId),true);
  assert.equal((await getActive(alias))?.sessionVerifier,secret);
  const child=spawnSync(process.execPath,['--experimental-strip-types','--input-type=module',
    '-e',"import {getActive} from './apps/web/src/auth/server/initial-store.ts';console.log((await getActive(process.argv[1]))?.ownerId??'NONE')",'--',alias],
    {cwd:root,encoding:'utf8',env:process.env});
  assert.equal(child.status,0,child.stderr);
  assert.equal(child.stdout.trim(),'synthetic_owner_A',
    'negative-leading alias passed unchanged as argv[1] into a separate worker');
  await revokeAlias(alias);
  assert.equal(await getActive(alias),null);
});

test('logout hint stays encrypted in the alias and is used only in the IdP URL',async()=>{
  const alias=fresh(),receiptId=randomUUID(),idTokenHint='fixture.header.signature';
  await writePending(alias,{attemptId:randomUUID(),receiptId,ownerId:'fixture-owner',
    epoch:0,generation:0,sessionVerifier:fresh(),idTokenHint});
  const stored=await readFile(join(dir,'alias-'+digest(alias)+'.json'),'utf8');
  assert.equal(stored.includes(idTokenHint),false);
  assert.equal(await activate(alias,receiptId),true);
  const active=await getActive(alias);
  assert.equal(active?.idTokenHint,idTokenHint);
  const endpoint=keycloakLogoutUrl('https://ragfinance.ir','https://ragfinance.ir',active.idTokenHint);
  assert.equal(endpoint.searchParams.get('id_token_hint'),idTokenHint);
  assert.equal(endpoint.searchParams.get('post_logout_redirect_uri'),'https://ragfinance.ir/api/auth/callback');
  await revokeAlias(alias);
});

test('UIAUTH03: same-origin HTTPS/Origin/CSRF, HttpOnly Host-only cookie',()=>{
  const initiator=fresh(),token=csrf(initiator);
  const headers={'origin':'https://127.0.0.1:3443','sec-fetch-site':'same-origin',
    'x-auth-ci-proxy-proof':process.env.AUTH_CI_PROXY_SECRET};
  const make=(patch={})=>new Request('http://127.0.0.1:3000/api/auth/login',
    {method:'POST',headers:{...headers,...patch,'cookie':INIT+'='+initiator}});
  assert.equal(secureBrowser(make()),true);
  assert.equal(mutationAllowed(make(),token,csrf(initiator)),true);
  assert.equal(mutationAllowed(make(),fresh(),csrf(initiator)),false);
  assert.equal(mutationAllowed(make({origin:'https://evil.invalid'}),token,token),false);
  assert.equal(mutationAllowed(make({'sec-fetch-site':'cross-site'}),token,token),false);
  assert.equal(secureBrowser(make({'x-auth-ci-proxy-proof':'forged'})),false);
  assert.equal(cookie(make(),INIT),initiator);
  const response=new Response(null);
  appendCookie(response,SESSION,fresh(),500);
  const cookieText=response.headers.get('set-cookie')??'';
  for(const name of ['Secure','HttpOnly','SameSite=Lax','Path=/'])
    assert.ok(cookieText.includes(name));
  assert.ok(!cookieText.includes('Domain='));
});

test('UIAUTH04: Node -e uses -- to preserve a leading-hyphen data argument',()=>{
  const value='-'+fresh().slice(1);
  const child=spawnSync(process.execPath,[
    '--experimental-strip-types','--input-type=module',
    '-e','process.stdout.write(process.argv[1]??"MISSING")','--',value
  ],{cwd:root,encoding:'utf8',env:process.env});
  assert.equal(child.status,0,child.stderr);
  assert.equal(child.stdout,value);
});


test('an unreadable alias is a service failure while a missing alias is invalid',async()=>{
  const alias=fresh();
  const path=join(dir,'alias-'+digest(alias)+'.json');
  assert.equal(await getActive(alias),null);
  await writeFile(path,'{invalid fixture',{mode:0o600});
  try{
    await assert.rejects(getActive(alias),/AUTH_STORE_UNAVAILABLE/);
  }finally{
    await rm(path,{force:true});
  }
});

test('soft-delete requires an authenticated alias, same origin and its CSRF token',async()=>{
  const {forwardHistoryProxy}=await import('../../../apps/web/src/history/proxy.ts');
  const alias=fresh(),receiptId=randomUUID();
  await writePending(alias,{attemptId:randomUUID(),receiptId,ownerId:'fixture-owner',
    epoch:0,generation:0,sessionVerifier:fresh()});
  assert.equal(await activate(alias,receiptId),true);
  const oldLogin=process.env.AUTH_CI_LOGIN_MODE,oldDemo=process.env.AUTH_CI_DEMO_MODE;
  process.env.AUTH_CI_LOGIN_MODE='true';
  process.env.AUTH_CI_DEMO_MODE='true';
  const origin=process.env.AUTH_CI_PUBLIC_ORIGIN;
  const route=['conversations','thread-1','soft-delete'];
  const headers={'x-auth-ci-proxy-proof':process.env.AUTH_CI_PROXY_SECRET,
    origin,'sec-fetch-site':'same-origin',cookie:SESSION+'='+alias};
  function request(extra={},body){
    return new Request(origin+'/api/history/'+route.join('/'),{
      method:'POST',headers:{...headers,...extra},body,
    });
  }
  try{
    assert.equal((await forwardHistoryProxy(request({cookie:''}),route)).status,401);
    assert.equal((await forwardHistoryProxy(request(),route)).status,403);
    assert.equal((await forwardHistoryProxy(request({
      'x-csrf-token':csrf(alias),origin:'https://other.invalid',
    }),route)).status,403);
    assert.equal((await forwardHistoryProxy(request({
      'x-csrf-token':csrf(alias),
    },'{}'),route)).status,422);
  }finally{
    await revokeAlias(alias);
    if(oldLogin===undefined)delete process.env.AUTH_CI_LOGIN_MODE;
    else process.env.AUTH_CI_LOGIN_MODE=oldLogin;
    if(oldDemo===undefined)delete process.env.AUTH_CI_DEMO_MODE;
    else process.env.AUTH_CI_DEMO_MODE=oldDemo;
  }
});
