// Local Playwright smoke for the built Web app and a synthetic Product peer.
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {createServer as httpServer, request} from 'node:http';
import {createServer as httpsServer} from 'node:https';
import {once} from 'node:events';
import {fileURLToPath} from 'node:url';
import {activate, getActive, writePending} from '../../../../apps/web/src/auth/server/initial-store.ts';
import {freshCookie, INIT, SESSION} from '../../../../apps/web/src/auth/server/initial-browser.ts';

const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const root = new URL('../../../../', import.meta.url);
const scratch = await mkdtemp('/tmp/rag-sidebar-logout-');
const servers = [];
let next, browser;
async function listen(server) {
  servers.push(server);
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  return server.address().port;
}
try {
  const keyPath = scratch + '/tls.key';
  const certPath = scratch + '/tls.pem';
  const opensslConfig = scratch + '/openssl.cnf';
  await writeFile(opensslConfig,
    '[req]\ndistinguished_name=dn\n[dn]\n[extensions]\nsubjectAltName=IP:127.0.0.1\n');
  execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes',
    '-config', opensslConfig, '-subj', '/CN=127.0.0.1', '-extensions', 'extensions',
    '-days', '1', '-keyout', keyPath, '-out', certPath], {stdio:'ignore'});
  const [key, cert] = await Promise.all([readFile(keyPath), readFile(certPath)]);
  const registry = JSON.parse(await readFile(new URL(
    'packages/contracts/fixtures/product.v1.cases.json', root), 'utf8'));
  const fixture = id => structuredClone(registry.cases.find(entry =>
    entry.case_id===id&&entry.expected_valid).document);
  const listFixture=fixture('valid_paginated_conversations');
  listFixture.items=[];
  Object.assign(listFixture.page,{limit:2,has_more:false,next_cursor:null});
  let revokeCalls = 0;
  let sidebarMutation;
  const privatePort = await listen(httpsServer({key, cert, ca:cert,
    requestCert:true, rejectUnauthorized:true}, async (req, res) => {
    if (req.method==='GET'&&/^\/v1\/conversations\?limit=(?:2|20)$/.test(req.url)) {
      res.setHeader('Content-Type','application/json');
      res.end(JSON.stringify({...listFixture,page:{...listFixture.page,limit:Number(req.url.split("=")[1])}}));
      return;
    }
    if(req.method==='GET'&&req.url==='/v1/coach/turns/history?conversation_id=thread-fixture&message_ids=msg_1%2Cmsg_2'){
      assert.match(req.headers.authorization,/^BFF-Assertion /);
      res.setHeader('Content-Type','application/json');
      res.end(JSON.stringify({conversation_id:'thread-fixture',owner_user_id:'fixture-owner',results:{}}));
      return;
    }
    if(req.method==='POST'&&req.url==='/v1/coach/turns/cancel'){
      assert.match(req.headers.authorization,/^BFF-Assertion /);
      let body='';
      for await(const part of req)body+=part;
      assert.deepEqual(JSON.parse(body),{idempotency_key:'fixture-cancel-key'});
      res.setHeader('Content-Type','application/json');
      res.end(JSON.stringify({state:'CANCELLED'}));
      return;
    }
    if (req.method==='POST'&&req.url==='/v1/conversations/thread-fixture/soft-delete') {
      let size=0;
      for await (const chunk of req) size+=chunk.length;
      assert.equal(size,0);
      assert.match(req.headers.authorization,/^BFF-Assertion /);
      res.setHeader('Content-Type','application/json');
      res.end(JSON.stringify({deleted_at:'2026-01-01T00:00:00Z'}));
      return;
    }
    if(req.method==='POST'&&req.url==='/v1/conversations/thread-fixture/sidebar'){
      assert.match(req.headers.authorization,/^BFF-Assertion /);
      let payload='';
      for await(const piece of req)payload+=piece;
      sidebarMutation(JSON.parse(payload));
      res.setHeader('Content-Type','application/json');
      res.end(JSON.stringify({updated:true}));
      return;
    }
    if (req.method !== 'POST' || req.url !== '/internal/auth/session/v1/revoke-one') {
      res.writeHead(503).end();
      return;
    }
    revokeCalls++;
    let body = '';
    for await (const chunk of req) body += chunk;
    const {operation_id} = JSON.parse(body);
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({state:'REVOKED_COMMITTED', operation_id}));
  }));
  const proof = freshCookie();
  const reservation = httpServer();
  const nextPort = await listen(reservation);
  await new Promise(resolve => reservation.close(resolve));
  const proxyPort = await listen(httpsServer({key, cert}, (req, res) => {
    const upstream = request({host:'127.0.0.1', port:nextPort, method:req.method,
      path:req.url, headers:{...req.headers, 'x-auth-ci-proxy-proof':proof}}, reply => {
      res.writeHead(reply.statusCode, reply.headers);
      reply.pipe(res);
    });
    upstream.on('error', () => res.writeHead(503).end());
    req.pipe(upstream);
  }));
  const origin = 'https://127.0.0.1:' + proxyPort;
  Object.assign(process.env, {
    CI:'true', AUTH_CI_LOGIN_MODE:'true', AUTH_CI_DEMO_MODE:'true', AUTH_CI_PUBLIC_ORIGIN:origin,
    AUTH_CI_CSRF_SECRET:freshCookie(), AUTH_CI_PROXY_SECRET:proof,
    AUTH_CI_SHARED_STORE_DIR:scratch, AUTH_CI_ALIAS_AES_KEY:freshCookie(),
    AUTH_CI_IDP_AUTHORIZATION_ORIGIN:'http://127.0.0.1:9',
    AUTH_CI_PRODUCT_ORIGIN:'https://127.0.0.1:' + privatePort,
    AUTH_CI_PRODUCT_ISSUER:'urn:fixture:web', AUTH_CI_PRODUCT_AUDIENCE:'urn:fixture:product',
    AUTH_CI_PRODUCT_KID:'fixture', AUTH_CI_PRODUCT_SIGN_KEY:keyPath,
    AUTH_CI_BOOTSTRAP_CA:certPath, AUTH_CI_BOOTSTRAP_CERT:certPath, AUTH_CI_BOOTSTRAP_KEY:keyPath,
  });
  next = spawn(process.execPath, ['node_modules/next/dist/bin/next', 'start',
    '-H', '127.0.0.1', '-p', String(nextPort)], {
    cwd:fileURLToPath(new URL('apps/web/', root)), stdio:'ignore',
  });
  for (let attempt = 0; ; attempt++) {
    try {
      if ((await fetch('http://127.0.0.1:' + nextPort)).ok) break;
    } catch { /* Wait for isolated Next process. */ }
    if (attempt === 60 || next.exitCode !== null) throw new Error('Next did not start');
    await new Promise(resolve => setTimeout(resolve, 200));
  }

  browser = await chromium.launch({
    executablePath:process.env.CHROMIUM_EXECUTABLE, headless:true,
  });
  const stale=await browser.newContext({ignoreHTTPSErrors:true});
  await stale.addCookies([{name:SESSION,value:freshCookie(),url:origin,secure:true,httpOnly:true}]);
  const rejected=await stale.request.get(origin+'/api/history/conversations?limit=2');
  assert.equal(rejected.status(),401);
  assert.equal((await rejected.json()).error,'AUTH_REQUIRED');
  const anonymousPage=await stale.newPage();
  await anonymousPage.goto(origin+'/');
  await anonymousPage.getByTestId('login-submit').waitFor();
  assert.equal(new URL(anonymousPage.url()).pathname,'/login');
  assert.equal(await anonymousPage.getByTestId('sidebar-logout').count(),0);
  assert.ok((await stale.cookies(origin)).every(cookie=>cookie.name!==SESSION));
  await stale.close();

  for (const mobile of [false, true]) {
    const handle = freshCookie();
    const receiptId = randomUUID();
    const displayName=mobile?'pilot_fixture':'کاربر آزمایشی';
    const claims={name:mobile?'\u202einvalid':'  کاربر آزمایشی  ',preferred_username:'pilot_fixture'};
    await writePending(handle, {attemptId:randomUUID(), receiptId, ownerId:'fixture-owner',
      epoch:0, generation:0, sessionVerifier:freshCookie(),
      idTokenHint:'fixture.'+Buffer.from(JSON.stringify(claims)).toString('base64url')+'.fixture'});
    assert.equal(await activate(handle, receiptId), true);
    const context = await browser.newContext({ignoreHTTPSErrors:true,
      hasTouch:mobile,
      viewport:mobile ? {width:390,height:844} : {width:1280,height:800}});
    const realm = '/realms/finance-staging/';
    const realmCookies = ['KEYCLOAK_IDENTITY', 'KEYCLOAK_SESSION'];
    await context.addCookies([{name:SESSION,value:handle,url:origin,secure:true,httpOnly:true},
      ...realmCookies.map(name => ({name,value:'fixture',domain:'127.0.0.1',
        path:realm,secure:true,httpOnly:true}))]);
    const page = await context.newPage();
    let removed = false;
    let archived = false, pinned = false, title = 'گفت‌وگوی آزمایشی';
    const folderId='a'.repeat(32);
    let name=null, membership=null;
    await page.route('**/api/history/folders',route=>{
      if(route.request().method()==='POST'){
        const data=route.request().postDataJSON();
        name=data.action==='delete'?null:data.name;
        if(!name)membership=null;
        return route.fulfill({json:{id:folderId}});
      }
      return route.fulfill({json:{owner_user_id:listFixture.scope_user_id,
        items:name?[{id:folderId,name,active_count:!removed&&!archived&&membership===folderId?1:0}]:[]}});
    });
    await page.route('**/api/product-capabilities', route=>route.fulfill({json:{
      kind:'ui_runtime_capabilities',contract_version:'ui.runtime_capabilities.v2',
      send_mode:'LIVE_DISPATCH',engine_available:true,generation_available:true,
    }}));
    await page.route('**/api/auth/sessions', route=>route.fulfill({json:{sessions:[]}}));
    await page.route('**/api/history/conversations?*', route=>{
      const query=new URL(route.request().url()).searchParams;
      const filter=query.get('folder');
      const visible=!removed&&(query.get('view')==='archived')===archived&&
        (!filter||(filter==='-'?!membership:filter===membership));
      return route.fulfill({json:{
        ...listFixture,
        items:visible?[{...fixture('valid_conversation'),conversation_id:'thread-fixture',title}]:[],
        sidebar:visible?{'thread-fixture':{pinned_at:pinned?'2026-03-01T00:00:00Z':null}}:{},
        page:{...listFixture.page,limit:Number(query.get('limit'))},
      }});
    });
    sidebarMutation=({action,value})=>{
      if(action==='pin')pinned=value;
      if(action==='archive')archived=value;
      if(action==='rename')title=value;
      if(action==='move')membership=value;
    };
    await page.route('**/api/history/conversations/thread-fixture/messages?*', route=>{
      const doc=fixture('valid_history_messages_page');
      return route.fulfill({json:{...doc,conversation_id:'thread-fixture',items:[],answers:[],
        page:{limit:30,has_more:false,next_cursor:null}}});
    });
    await page.goto(origin + (mobile ? '/history' : '/'));
    if (mobile) await page.getByRole('button', {name:'بازکردن فهرست گفت‌وگوها'}).click();
    assert.equal((await context.request.get(origin+'/api/history/conversations?limit=2')).status(),200);
    const coachPage=await context.request.get(origin+'/api/coach/turns/history?conversation_id=thread-fixture&message_ids=msg_1%2Cmsg_2');
    assert.equal(coachPage.status(),200);
    assert.deepEqual((await coachPage.json()).results,{});
    assert.equal((await context.request.get(origin+'/api/coach/turns/history?conversation_id=thread-fixture&message_ids=msg_1%2Cmsg_1')).status(),422);
    const cancelled=await page.evaluate(async()=>{
      const body=JSON.stringify({idempotency_key:'fixture-cancel-key'});
      const rejected=await fetch('/api/coach/turns/cancel',{method:'POST',
        headers:{'Content-Type':'application/json'},body});
      const csrf=document.querySelector('form[action="/api/auth/logout"] input[name=csrf]').value;
      const response=await fetch('/api/coach/turns/cancel',{method:'POST',
        headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body});
      return {rejected:rejected.status,status:response.status,receipt:await response.json()};
    });
    assert.deepEqual(cancelled,{rejected:403,status:200,receipt:{state:'CANCELLED'}});
    const submit = page.getByTestId('sidebar-logout');
    const account=page.getByTestId('sidebar-account');
    const accountMenu=page.getByRole('menu',{name:'منوی حساب کاربری'});
    const openAccount=()=>account.click();
    await account.waitFor();
    await openAccount();
    await accountMenu.getByText(displayName,{exact:true}).waitFor();
    await page.keyboard.press('Escape');
    await accountMenu.waitFor({state:'hidden'});
    assert.doesNotMatch(await account.textContent(),/پایلوت/);
    await page.reload();
    if(mobile)await page.getByRole('button',{name:'بازکردن فهرست گفت‌وگوها'}).click();
    await openAccount();
    await accountMenu.getByText(displayName,{exact:true}).waitFor();
    await page.keyboard.press('Escape');
    await accountMenu.waitFor({state:'hidden'});
    assert.equal((await context.request.get(origin + '/api/auth/logout')).status(), 405);
    const row=page.getByTestId('conversation-thread-fixture');
    const menu=page.getByRole('menu',{name:'گزینه‌های گفت‌وگو'});
    const deletion=page.getByRole('dialog',{name:'این گفت‌وگو حذف شود؟'});
    await row.waitFor();
    assert.equal(await page.locator('.conversation-delete').count(),0);
    for(const name of ['پلن','شخصی‌سازی','پروفایل','تنظیمات','پشتیبانی']){
      const dialog=page.getByRole('dialog',{name,exact:true});
      const open=async()=>{
        await openAccount();
        await accountMenu.getByRole('menuitem',{name,exact:true}).click();
        await dialog.waitFor();
      };
      await open();
      const panel=await dialog.boundingBox();
      const close=await dialog.getByRole('button',{name:'بستن',exact:true}).boundingBox();
      assert.ok(close.x-panel.x<36,'close is aligned left in RTL');
      assert.ok(panel.y+panel.height-close.y-close.height<36,'close is aligned at the bottom');
      await page.mouse.click(4,4);
      await dialog.waitFor({state:'hidden'});
      await open();
      await page.keyboard.press('Escape');
      await dialog.waitFor({state:'hidden'});
    }
    if(!mobile){
      await openAccount();
      assert.deepEqual(await accountMenu.getByRole('menuitem').allTextContents(),
        ['پلن','شخصی‌سازی','پروفایل','تنظیمات','پشتیبانی','خروج از حساب کاربری']);
      await page.keyboard.press('Escape');
      await accountMenu.waitFor({state:'hidden'});
      assert.equal(await account.evaluate(el=>el===document.activeElement),true);
      await openAccount();
      await accountMenu.waitFor();
      await page.mouse.click(12,12);
      await accountMenu.waitFor({state:'hidden'});
      assert.equal(await page.locator('.history-sidebar-scroll').evaluate(
        el=>getComputedStyle(el).scrollbarWidth),'none');
      await openAccount();
      await accountMenu.getByRole('menuitem',{name:'تنظیمات'}).click();
      const settingsDialog=page.getByRole('dialog',{name:'تنظیمات'});
      const navigation=settingsDialog.getByRole('navigation',{name:'بخش‌های تنظیمات'});
      assert.deepEqual(await navigation.getByRole('button').allTextContents(),['نشست‌های فعال','مصرف','آرشیو']);
      const settingsBounds=await settingsDialog.boundingBox();
      await page.mouse.click(settingsBounds.x+5,settingsBounds.y+5);
      assert.equal(await settingsDialog.isVisible(),true,'clicking dialog padding keeps it open');
      await page.mouse.click(12,12);
      await settingsDialog.waitFor({state:'hidden'});
      assert.equal(await account.evaluate(el=>el===document.activeElement),true);
      await openAccount();
      await accountMenu.getByRole('menuitem',{name:'تنظیمات'}).click();
      await page.keyboard.press('Escape');
      await settingsDialog.waitFor({state:'hidden'});
      await openAccount();
      await accountMenu.getByRole('menuitem',{name:'تنظیمات'}).click();
      await navigation.getByRole('button',{name:'نشست‌های فعال'}).click();
      await settingsDialog.getByRole('button',{name:'مدیریت نشست‌ها'}).click();
      const sessions=page.getByRole('dialog',{name:'نشست‌های فعال'});
      await sessions.waitFor();
      await sessions.getByRole('button',{name:'بستن'}).click();
      await settingsDialog.getByRole('button',{name:'بستن'}).click();
      await openAccount();
      await accountMenu.getByRole('menuitem',{name:'پلن',exact:true}).click();
      const plan=page.getByRole('dialog',{name:'پلن',exact:true});
      await plan.getByRole('heading',{name:'پلن فعلی'}).waitFor();
      await plan.getByRole('heading',{name:'ارتقای پلن'}).waitFor();
      await plan.getByRole('button',{name:'بستن'}).click();
      await openAccount();
      await accountMenu.getByRole('menuitem',{name:'پروفایل'}).click();
      const profile=page.getByRole('dialog',{name:'پروفایل'});
      await profile.getByText(displayName,{exact:true}).waitFor();
      await profile.getByRole('button',{name:'بستن'}).click();
      const chatUrl=page.url();
      await openAccount();
      await accountMenu.getByRole('menuitem',{name:'پشتیبانی'}).click();
      const support=page.getByRole('dialog',{name:'پشتیبانی'});
      await support.waitFor();
      assert.equal(page.url(),chatUrl,'opening support preserves the current chat URL');
      for(const heading of ['راهنما','راه‌های ارتباطی','گزارش مشکل']){
        await support.getByRole('heading',{name:heading,exact:true}).waitFor();
      }
      assert.equal(await support.getByRole('link').count(),0);
      await page.mouse.click(12,12);
      await support.waitFor({state:'hidden'});
      await openAccount();
      await accountMenu.getByRole('menuitem',{name:'پشتیبانی'}).click();
      await page.keyboard.press('Escape');
      await support.waitFor({state:'hidden'});
      assert.equal(await account.evaluate(el=>el===document.activeElement),true);
      const legacySupport=await context.newPage();
      await legacySupport.goto(origin+'/support');
      await legacySupport.waitForURL('**/history?support=1');
      await legacySupport.getByRole('dialog',{name:'پشتیبانی'}).waitFor();
      await legacySupport.close();
      await row.waitFor();
      const missingCsrf=await page.evaluate(()=>fetch('/api/history/conversations/thread-fixture/sidebar',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'pin',value:true}),
      }).then(response=>response.status));
      assert.equal(missingCsrf,403);
      assert.equal(pinned,false);
      const open=()=>page.getByRole('button',{name:'گزینه‌های '+title}).click();
      const action=name=>menu.getByRole('menuitem',{name,exact:true}).click();
      await page.getByRole('button',{name:'+ پوشهٔ جدید',exact:true}).click();
      const createFolder=page.getByRole('dialog',{name:'پوشهٔ جدید'});
      await createFolder.getByRole('textbox').fill('بودجه');
      await createFolder.getByRole('textbox').press('Enter');
      await page.locator(`button[aria-controls="folder-${folderId}"]`).click();
      await open();
      await action('انتقال به پوشه');
      const move=page.getByRole('dialog',{name:'انتقال به پوشه'});
      await move.getByRole('combobox').selectOption(folderId);
      await move.getByRole('button',{name:'انتقال',exact:true}).click();
      await page.locator('#folder-'+folderId).getByTestId('conversation-thread-fixture').waitFor();
      const folderTrigger=page.getByRole('button',{name:'گزینه‌های پوشهٔ بودجه'});
      const folderMenu=page.getByRole('menu',{name:'گزینه‌های پوشهٔ بودجه'});
      await folderTrigger.click();
      await folderMenu.waitFor();
      assert.deepEqual(await folderMenu.getByRole('menuitem').allTextContents(),['گفت‌وگوی جدید','تغییر نام پوشه','حذف پوشه']);
      assert.deepEqual(await folderMenu.evaluate(el=>{
        const style=getComputedStyle(el);
        const deletion=getComputedStyle(el.querySelector('.folder-delete'));
        return [style.position,style.direction,style.backgroundColor,style.borderRadius,
          deletion.color,el.parentElement===document.body];
      }),['fixed','rtl','rgb(255, 255, 255)','10px','rgb(153, 27, 27)',true]);
      const bounds=await folderMenu.boundingBox();
      const folderTitle=await folderTrigger.evaluate(el=>el.previousElementSibling.getBoundingClientRect().toJSON());
      assert.ok(bounds.x>=0&&bounds.y>=0&&bounds.x+bounds.width<=1280&&bounds.y+bounds.height<=800);
      assert.ok(bounds.x+bounds.width<=folderTitle.left||bounds.x>=folderTitle.right||
        bounds.y+bounds.height<=folderTitle.top||bounds.y>=folderTitle.bottom,'menu must not overlap folder title');
      await page.mouse.click(12,12);
      await folderMenu.waitFor({state:'hidden'});
      await folderTrigger.click();
      await page.keyboard.press('Escape');
      await folderMenu.waitFor({state:'hidden'});
      assert.equal(await folderTrigger.evaluate(el=>el===document.activeElement),true);
      await folderTrigger.click();
      await folderMenu.getByRole('menuitem',{name:'تغییر نام پوشه'}).click();
      const renameFolder=page.getByRole('dialog',{name:'تغییر نام پوشه'});
      await renameFolder.getByRole('textbox').fill('هزینه‌ها');
      await renameFolder.getByRole('textbox').press('Enter');
      await page.getByLabel('گزینه‌های پوشهٔ هزینه‌ها').click();
      await page.getByRole('menuitem',{name:'حذف پوشه',exact:true}).click();
      await page.getByRole('dialog',{name:'حذف پوشه'}).getByRole('button',{name:'حذف پوشه'}).click();
      await page.getByRole('navigation',{name:'مکالمات ثبت‌شده'}).getByTestId('conversation-thread-fixture').waitFor();
      await open();
      assert.equal(await menu.getByRole('menuitem').count(),5);
      await action('سنجاق کردن');
      await row.getByLabel('سنجاق‌شده').waitFor();
      await open();
      await action('برداشتن سنجاق');
      await row.getByLabel('سنجاق‌شده').waitFor({state:'hidden'});
      await open();
      await action('تغییر نام');
      const rename=page.getByRole('dialog',{name:'تغییر نام گفت‌وگو'});
      await rename.getByRole('textbox').fill('  <عنوان تازه>  ');
      await rename.getByRole('textbox').press('Enter');
      await row.getByText('<عنوان تازه>',{exact:true}).waitFor();
      await open();
      await action('آرشیو کردن');
      await row.waitFor({state:'hidden'});
      assert.equal(await page.locator('.conversation-view-switch').count(),0);
      await openAccount();
      await accountMenu.getByRole('menuitem',{name:'تنظیمات'}).click();
      const settings=page.getByRole('dialog',{name:'تنظیمات'});
      await settings.getByRole('heading',{name:'گفت‌وگوهای آرشیوشده'}).waitFor();
      const archivedRow=settings.getByTestId('archived-thread-fixture');
      await archivedRow.waitFor();
      await archivedRow.click();
      await settings.waitFor({state:'hidden'});
      await openAccount();
      await accountMenu.getByRole('menuitem',{name:'تنظیمات'}).click();
      await archivedRow.waitFor();
      await settings.getByRole('button',{name:'خروج از آرشیو'}).click();
      await archivedRow.waitFor({state:'hidden'});
      await settings.getByRole('button',{name:'بستن'}).click();
      await row.waitFor();
    }
    if(mobile){
      await page.getByRole('button',{name:'+ پوشهٔ جدید',exact:true}).click();
      const mobileFolder=page.getByRole('dialog',{name:'پوشهٔ جدید'});
      await mobileFolder.getByRole('textbox').fill('پوشهٔ موبایل');
      await mobileFolder.getByRole('textbox').press('Enter');
      const mobileTrigger=page.getByRole('button',{name:'گزینه‌های پوشهٔ پوشهٔ موبایل'});
      await mobileTrigger.click();
      const mobileMenu=page.getByRole('menu',{name:'گزینه‌های پوشهٔ پوشهٔ موبایل'});
      await mobileMenu.waitFor();
      const mobileBounds=await mobileMenu.boundingBox();
      const mobileRow=await mobileTrigger.evaluate(el=>el.parentElement.getBoundingClientRect().toJSON());
      assert.ok(mobileBounds.x>=0&&mobileBounds.x+mobileBounds.width<=390);
      assert.ok(mobileBounds.y>=mobileRow.bottom||mobileBounds.y+mobileBounds.height<=mobileRow.top);
      await page.keyboard.press('Escape');
      await mobileMenu.waitFor({state:'hidden'});
      const touch=type=>row.evaluate((el,type)=>{
        const rect=el.getBoundingClientRect();
        const point=new Touch({identifier:1,target:el,clientX:rect.x+10,clientY:rect.y+10});
        el.dispatchEvent(new TouchEvent(type,{bubbles:true,touches:type==='touchend'?[]:[point]}));
      },type);
      await touch('touchstart');
      await touch('touchmove');
      await assert.rejects(menu.waitFor({timeout:650}),{name:'TimeoutError'});
      await touch('touchend');
      await touch('touchstart');
      await menu.waitFor();
      await touch('touchend');
    }else{
      await row.click({button:'right'});
      await menu.waitFor();
      await page.keyboard.press('Escape');
      await menu.waitFor({state:'hidden'});
      assert.equal(await row.evaluate(el=>el===document.activeElement),true);
      await row.press('Shift+F10');
      await menu.waitFor();
      await page.locator('.history-message-pane').click({position:{x:10,y:10}});
      await menu.waitFor({state:'hidden'});
      await row.click({button:'right'});
    }
    await menu.getByRole('menuitem',{name:'حذف گفت‌وگو'}).click();
    await deletion.waitFor();
    removed=true;
    const [deleted]=await Promise.all([
      page.waitForResponse(res=>res.url().endsWith('/thread-fixture/soft-delete')),
      deletion.getByRole('button',{name:'حذف گفت‌وگو'}).click(),
    ]);
    assert.equal(deleted.status(),200,'real Next transport forwards a zero-byte mutation');
    await row.waitFor({state:'hidden'});
    await page.waitForFunction(()=>document.activeElement?.id==='product-question');
    const blocked = await page.evaluate(async () => (await fetch('/api/auth/logout', {
      method:'POST', credentials:'same-origin', body:new URLSearchParams({csrf:'invalid'}),
    })).status);
    assert.equal(blocked, 403);
    assert.equal(revokeCalls, mobile ? 1 : 0);
    assert.ok(await getActive(handle));
    await openAccount();
    await submit.click();
    const confirmation = page.getByRole('dialog', {name:'از حساب کاربری خارج می‌شوید؟'});
    await confirmation.getByRole('button', {name:'انصراف'}).click();
    assert.equal(await confirmation.isVisible(),false);
    assert.ok(await getActive(handle));
    await openAccount();
    await submit.click();
    await page.keyboard.press('Escape');
    assert.equal(await confirmation.isVisible(),false);
    await openAccount();
    await submit.click();
    const [receipt] = await Promise.all([
      page.waitForResponse(res => res.url() === origin + '/api/auth/logout' &&
        res.request().method() === 'POST'),
      confirmation.getByRole('button', {name:'بله، خروج'}).click(),
    ]);
    assert.equal(receipt.status(), 303);
    assert.ok((await receipt.headerValues('set-cookie')).some(value=>
      value.startsWith(INIT+'=;')&&value.includes('Max-Age=0')));
    for (const name of realmCookies) {
      assert.ok((await receipt.headerValues('set-cookie')).some(value =>
        value.startsWith(name + '=;') && value.includes('Path=' + realm + ';') &&
        value.includes('Max-Age=0')));
    }
    await page.getByTestId('logout-success').waitFor();
    await page.getByTestId('login-submit').waitFor();
    assert.equal(new URL(page.url()).pathname, '/login');
    assert.equal(await getActive(handle), null);
    const cookies = await context.cookies(origin + realm);
    assert.ok(cookies.every(cookie => cookie.name !== SESSION && !realmCookies.includes(cookie.name)));
    await page.goto(origin+'/history');
    await page.getByTestId('login-submit').waitFor();
    assert.equal(new URL(page.url()).pathname,'/login');
    assert.equal(await account.count(),0);
    await context.close();
    console.log((mobile ? 'mobile /history' : 'desktop /') + ': CSRF 403, logout POST 303, cookies removed');
  }
  assert.equal(revokeCalls, 2);

  const page = await browser.newPage({viewport:{width:390,height:844}});
  const css = await readFile(new URL('infra/arvan-staging/themes/moshaver-mali/login/resources/css/moshaver.css', root), 'utf8');
  await page.setContent(`<style>
    .pf-v5-c-login__main-header{border-top:4px solid blue}
    ${css}</style><main class="pf-v5-c-login__main">
    <header class="pf-v5-c-login__main-header"><b>ورود</b><span class="mm-badge"></span></header>
    <span class="pf-v5-c-form-control__utilities">!</span>
    <span class="kc-feedback-text">رمز عبور اشتباه است</span></main>`);
  assert.equal(await page.locator('header').evaluate(el => getComputedStyle(el).borderTopWidth), '0px');
  assert.equal(await page.locator('.mm-badge').evaluate(el => getComputedStyle(el).direction), 'ltr');
  assert.match(await page.locator('.mm-badge').evaluate(el => getComputedStyle(el).backgroundSize),
    /^3px 6px, 3px 10px, 3px 15px/);
  assert.equal(await page.locator('.pf-v5-c-form-control__utilities').isVisible(), false);
  assert.equal(await page.locator('.kc-feedback-text').isVisible(), true);
  const errorCss = await readFile(new URL('infra/arvan-staging/themes/moshaver-mali/login/resources/css/field-errors-v2.css', root), 'utf8');
  await page.setContent(`<style>.pf-v5-c-form-control__utilities{display:flex}${errorCss}</style>
    <form id="kc-form-login"><span class="pf-v5-c-form-control pf-m-error">
      <input id="username" aria-invalid="true" value="test1">
      <span class="pf-v5-c-form-control__utilities">!</span>
    </span></form>`);
  assert.equal(await page.locator('.pf-v5-c-form-control__utilities').isVisible(), false);
  const marker = await page.locator('#username').evaluate(el => {
    const css = getComputedStyle(el);
    return {padding:css.paddingRight, position:css.backgroundPosition, image:css.backgroundImage};
  });
  assert.equal(marker.padding,'36px');
  assert.match(marker.position,/calc\(100% - 12px\) 50%$/);
  assert.match(marker.image,/radial-gradient/);
  console.log('mobile theme CSS: inherited border removed, ascending bars, error marker in reserved gutter');
} finally {
  await browser?.close();
  if (next?.exitCode === null) next.kill();
  for (const server of servers) {
    if (server.listening) {
      server.closeAllConnections();
      await new Promise(resolve => server.close(resolve));
    }
  }
  await rm(scratch, {recursive:true, force:true});
}
