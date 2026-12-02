import {stagingRequested,stagingSessionLifetime} from '../../../../src/auth/server/private-staging.ts';
import {bootstrap,productRequest} from '../../../../src/auth/initial/index.ts';
import {isIP} from 'node:net';
import {validIdTokenHint,type Pending} from '../../../../src/auth/server/initial-store.ts';
import {findInitForState,claimInit,digest,equals,fresh,writePending,
  activate,revokeAlias} from '../../../../src/auth/initial/index.ts';
import {INIT,SESSION,cookie,secureBrowser,appendCookie,noStore,
  redirectLocal} from '../../../../src/auth/initial/index.ts';

export const runtime='nodejs';
export const dynamic='force-dynamic';
function parsePending(v:Record<string,unknown>,attemptId:string):Pending|null{
  if(v.state!=='ISSUED_PENDING_BINDING'||v.attempt_id!==attemptId||
     typeof v.receipt_id!=='string'||typeof v.owner_id!=='string'||
     typeof v.session_verifier!=='string'||
     !Number.isSafeInteger(v.epoch)||!Number.isSafeInteger(v.generation))
    return null;
  return {attemptId,receiptId:v.receipt_id,ownerId:v.owner_id,
    epoch:Number(v.epoch),generation:Number(v.generation),
    sessionVerifier:v.session_verifier,
    ...(validIdTokenHint(v.id_token_hint)?{idTokenHint:v.id_token_hint}:{}),
    ...(Array.isArray(v.account_keys)&&v.account_keys.length>=1&&v.account_keys.length<=2&&
      v.account_keys.every(k=>typeof k==='string'&&/^[a-f0-9]{64}$/.test(k))
      ?{accountKeys:v.account_keys}:{})};
}
function invalid():Response{return redirectLocal('/login?reason=auth_failed');}
export async function GET(request:Request):Promise<Response>{
  if(!secureBrowser(request))return new Response('Unavailable',{status:503,headers:noStore});
  const initiator=cookie(request,INIT);
  const params=new URL(request.url).searchParams;
  if(stagingRequested()&&params.size===1&&params.get('state')==='logged_out')
    return redirectLocal('/login');
  const code=params.getAll('code'),state=params.getAll('state'),issuer=params.getAll('iss');
  if(!initiator||code.length!==1||state.length!==1||issuer.length>1||
      !code[0]||code[0].length>2048||!state[0]||state[0].length>512||
      [...params.keys()].some(k=>!['code','state','iss','session_state'].includes(k))||
      params.getAll('session_state').length>1||params.has('error'))
    return invalid();
  try{
    const init=await findInitForState(state[0]);
    if(!init||!equals(init.initiatorHash,digest(initiator))||
       !await claimInit(init.attemptId))return invalid();
    const fields={attempt_id:init.attemptId,initiator_sha256:init.initiatorHash};
    const payload:Record<string,unknown>={...fields,
      bff_attempt_id:init.bffAttemptId,state:state[0],code:code[0]};
    if(issuer.length)payload.callback_issuer=issuer[0];
    const complete=await bootstrap('complete',payload);
    if(complete.status!==201)return stagingRequested()?invalid():new Response('Login unavailable',
      {status:complete.status===202?503:401,headers:noStore});
    const pending=parsePending(complete.data,init.attemptId);
    if(!pending)return stagingRequested()?invalid():new Response('Login unavailable',{status:503,headers:noStore});
    const alias=fresh();
    const abortPayload={...fields,receipt_id:pending.receiptId,
      owner_id:pending.ownerId,epoch:pending.epoch};
    let aliasHash:string;
    try{aliasHash=await writePending(alias,pending);}
    catch{
      // Never issue Cookie. ABORT handles PENDING, not revoke_one ACTIVE.
      await bootstrap('abort',abortPayload).catch(()=>null);
      return stagingRequested()?invalid():new Response('Login unavailable',{status:503,headers:noStore});
    }
    const ackPayload={...abortPayload,alias_sha256:aliasHash};
    let ack;
    try{ack=await bootstrap('ack',ackPayload);}catch{ack=null;}
    if(ack?.status!==200||ack.data.state!=='ACTIVE'){
      // One STATUS for a lost ACK receipt. An ACTIVE result alone is NOT
      // an ACK receipt and cannot authorize Cookie delivery.
      const status=await bootstrap('status',fields).catch(()=>null);
      if(status?.status===200&&status.data.state==='ACTIVE'){
        ack=await bootstrap('ack',ackPayload).catch(()=>null); // same receipt; fresh JTI
      }
    }
    if(ack?.status!==200||ack.data.state!=='ACTIVE'){
      await revokeAlias(alias);
      return stagingRequested()?invalid():new Response('Login unavailable',{status:503,headers:noStore});
    }
    if(!await activate(alias,pending.receiptId)){
      await revokeAlias(alias);
      return stagingRequested()?invalid():new Response('Login unavailable',{status:503,headers:noStore});
    }
    if(stagingRequested()){
      const ua=(request.headers.get('user-agent')??'').slice(0,512);
      const browser=/Edg(?:A|iOS)?\//.test(ua)?'Edge':/(?:Firefox|FxiOS)\//.test(ua)?'Firefox':
        /(?:Chrome|CriOS)\//.test(ua)?'Chrome':/Safari\//.test(ua)?'Safari':'unknown';
      const device=/iPad|Tablet|Android(?!.*Mobile)/i.test(ua)?'tablet':
        /Mobile|iPhone|Android/i.test(ua)?'mobile':ua?'desktop':'unknown';
      const ip=request.headers.get('x-forwarded-for')??'';
      const idp=complete.data.idp_session_id;
      const registered=typeof idp==='string'&&/^[A-Za-z0-9_~-]{8,128}(?![\s\S])/.test(idp)&&pending.idTokenHint
        ?await productRequest('session-device-action',pending,'','',JSON.stringify({
        action:'register',ip:isIP(ip)?ip:null,device,browser,
        idp,
      })).catch(()=>null):null;
      let confirmed=false;
      try{confirmed=registered?.status===200&&JSON.parse(registered.body)?.registered===true;}
      catch{/* An invalid receipt leaves the browser unauthenticated. */}
      if(!confirmed){
        await revokeAlias(alias);
        await productRequest('revoke',pending,'',crypto.randomUUID()).catch(()=>null);
        return invalid();
      }
    }
    const response=redirectLocal('/');
    appendCookie(response,SESSION,alias,stagingSessionLifetime()?.idle_seconds??500);
    appendCookie(response,INIT,'',0);
    return response;
  }catch{
    return stagingRequested()?invalid():new Response('Login unavailable',{status:503,headers:noStore});
  }
}
