/**
 * CI-only private Product session -> real API #50. Never a browser route.
 * Service-bound RS256 JWT + mTLS; exact raw method/path/query/body. No actor
 * sourced from the URL, request headers, or a user-selected fixture.
 */
import {createHash,createPrivateKey,randomBytes,sign} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {Readable} from 'node:stream';
import {request as httpsRequest} from 'node:https';
import type {IncomingMessage,ClientRequest} from 'node:http';
import {stagingRequested,stagingProfile,stagingSecret,stagingSendEnabled} from './private-staging.ts';

export type TrustedActive=Readonly<{ownerId:string;epoch:number;generation:number;
  sessionVerifier:string;accountKeys?:string[]}>;
export type ProductReply=Readonly<{status:number;body:string;errorCode?:string;stream?:ReadableStream<Uint8Array>;contentType?:string;sessionInvalid?:true;retryAfter?:string;correlation?:Readonly<Record<string,string>>}>;
// Only an exact pair from the verified private peer, never browser input.
export function historyCorrelation(requestId:unknown,traceId:unknown):Readonly<Record<string,string>>|undefined{
  const valid=(v:unknown):v is string=>typeof v==='string'&&/^[0-9a-f]{32}$/.test(v);
  return valid(requestId)&&valid(traceId)&&requestId!==traceId?{'X-Request-ID':requestId,'X-Trace-ID':traceId}:undefined;
}
// Keep successful history pages backpressured from the private API through
// the BFF. Releasing the downstream reader also cancels the upstream read.
export function streamProductHistory(source:Readable):ReadableStream<Uint8Array>{
  return Readable.toWeb(source,{strategy:{
    highWaterMark:64*1024,
    size:(chunk:Buffer)=>chunk.byteLength,
  }}) as ReadableStream<Uint8Array>;
}
const sha=(data:Buffer|string)=>createHash('sha256').update(data).digest('hex');
export function signedDocumentBody(body:Buffer,contentType:string):Buffer{
  return Buffer.from('phase4-document-body-v1\n'+body.length+'\n'+sha(body)+'\n'+contentType,'ascii');
}
const b64=(x:unknown)=>Buffer.from(JSON.stringify(x),'utf8').toString('base64url');
function deny():never{throw new Error('DEMO_PRODUCT_PRIVATE_API_UNAVAILABLE');}
async function privateConfig(){
  if(stagingRequested()){
    const p=stagingProfile();
    return {endpoint:new URL(p.product_origin),
      signKey:stagingSecret(p.product_sign_key_file),
      ca:stagingSecret(p.tls_ca_file),cert:stagingSecret(p.tls_client_cert_file),
      key:stagingSecret(p.tls_client_key_file),
      issuer:p.product_issuer,audience:p.product_audience,kid:p.product_kid};
  }
  if(process.env.CI!=='true'||process.env.AUTH_CI_DEMO_MODE!=='true')deny();
  let endpoint:URL;
  try{
    endpoint=new URL(process.env.AUTH_CI_PRODUCT_ORIGIN??'');
    if(endpoint.protocol!=='https:'||endpoint.hostname!=='127.0.0.1'||
       !endpoint.port||endpoint.pathname!=='/'||endpoint.search||endpoint.hash)deny();
  }catch{return deny();}
  const paths=['AUTH_CI_PRODUCT_SIGN_KEY','AUTH_CI_BOOTSTRAP_CA',
    'AUTH_CI_BOOTSTRAP_CERT','AUTH_CI_BOOTSTRAP_KEY'] as const;
  const contents=await Promise.all(paths.map(async k=>{
    const path=process.env[k]??'';
    if(!path.startsWith('/tmp/')||path.includes('..'))deny();
    return readFile(path,'utf8');
  }));
  const issuer=process.env.AUTH_CI_PRODUCT_ISSUER??'';
  const audience=process.env.AUTH_CI_PRODUCT_AUDIENCE??'';
  const kid=process.env.AUTH_CI_PRODUCT_KID??'';
  if(!issuer.startsWith('urn:')||!audience.startsWith('urn:')||
      !/^[A-Za-z0-9_.-]{1,80}$/.test(kid))deny();
  return {endpoint,signKey:contents[0],ca:contents[1],cert:contents[2],
    key:contents[3],issuer,audience,kid};
}
import {DOCUMENT_MAX_MULTIPART,LEDGER_MAX_MULTIPART,LEDGER_MAX_SMS_JSON,CONSULTATION_MAX_AUDIO,consultationAudioTypes,validMultipart} from '../../history/bounded-body.ts';

const coachRoutes={
  'learning-preferences-read':['GET','/v1/learning/preferences'],
  'learning-preferences-save':['POST','/v1/learning/preferences'],
  'learning-courses':['GET','/v1/learning/courses'],
  'learning-activity':['POST','/v1/learning/activity'],
  'coach-turn':['POST','/v1/coach/turns'],
  'coach-turn-status':['GET','/v1/coach/turns/status'],
  'coach-turn-history':['GET','/v1/coach/turns/history'],
  'coach-turn-cancel':['POST','/v1/coach/turns/cancel'],
  'coach-event':['POST','/v1/coach/events/ingest'],
  'learning-coach':['POST','/v1/learning/coach'],
  'learning-read':['GET','/v1/learning'],
  'learning-quiz':['POST','/v1/learning/quiz'],
  'learning-certificate':['POST','/v1/learning/certificate'],
  'learning-verify':['POST','/v1/learning/verify'],
  'profile-read':['GET','/v1/profile'],
  'profile-save':['POST','/v1/profile'],
  'ledger-list':['GET','/v1/ledger'],
  'ledger-create':['POST','/v1/ledger'],
  'ledger-update':['PUT','/v1/ledger/'],
  'ledger-delete':['DELETE','/v1/ledger/'],
  'ledger-monthly':['GET','/v1/ledger/monthly'],
  'ledger-tabular-preview':['POST','/v1/ledger/tabular/preview'],
  'ledger-tabular-confirm':['POST','/v1/ledger/tabular/confirm'],
  'ledger-sms-preview':['POST','/v1/ledger/sms/preview'],
  'ledger-sms-confirm':['POST','/v1/ledger/sms/confirm'],
  'document-upload':['POST','/v1/documents/upload'],
  'document-list':['GET','/v1/documents'],
  'document-detail':['GET','/v1/documents/'],
  'document-delete':['DELETE','/v1/documents/'],
  'document-edit':['PUT','/v1/documents/drafts/'],
  'document-confirm':['POST','/v1/documents/drafts/'],
  'document-discard':['POST','/v1/documents/drafts/'],
  'memar-summary':['GET','/v1/profile/memar-summary'],
  'memar-profile-save':['PUT','/v1/profile/memar-summary'],
  'worksheet-list':['GET','/v1/worksheets'],
  'worksheet-create':['POST','/v1/worksheets'],
  'worksheet-update':['PUT','/v1/worksheets/'],
  'worksheet-actions':['POST','/v1/worksheets/'],
  'assessment-active':['GET','/v1/assessments/active'],
  'assessment-draft':['GET','/v1/assessments/draft'],
  'assessment-save':['PUT','/v1/assessments/draft'],
  'assessment-submit':['POST','/v1/assessments/submit'],
  'assessment-packs':['GET','/v1/assessments/packs'],
  'assessment-pack':['GET','/v1/assessments/packs/'],
  'admin-pack-list':['GET','/v1/admin/assessment-packs'],
  'admin-pack-create':['POST','/v1/admin/assessment-packs'],
  'admin-pack-import':['POST','/v1/admin/assessment-packs/import'],
  'admin-pack-update':['PUT','/v1/admin/assessment-packs/'],
  'admin-pack-validate':['POST','/v1/admin/assessment-packs/'],
  'admin-pack-publish':['POST','/v1/admin/assessment-packs/'],
  'admin-pack-archive':['POST','/v1/admin/assessment-packs/'],
  'admin-pack-export':['GET','/v1/admin/assessment-packs/'],
  'actions-read':['GET','/v1/actions'],
  'actions-create':['POST','/v1/actions'],
  'actions-update':['PATCH','/v1/actions/'],
  'coach-access':['GET','/v1/coach-access'],
  'enrichment-queue':['GET','/v1/admin/enrichment/queue'],
  'enrichment-queue-status':['PATCH','/v1/admin/enrichment/queue/'],
  'enrichment-list':['GET','/v1/admin/enrichment/drafts'],
  'enrichment-create':['POST','/v1/admin/enrichment/drafts'],
  'enrichment-edit':['PATCH','/v1/admin/enrichment/drafts/'],
  'enrichment-generate':['POST','/v1/admin/enrichment/generate'],
  'enrichment-review':['POST','/v1/admin/enrichment/drafts/'],
  'enrichment-approve':['POST','/v1/admin/enrichment/drafts/'],
  'enrichment-publish':['POST','/v1/admin/enrichment/drafts/'],
  'enrichment-rollback':['POST','/v1/admin/enrichment/drafts/'],
  'enrichment-export':['GET','/v1/admin/enrichment/drafts/'],
  'qa-bank':['GET','/v1/qa-bank'],
  'billing-plans':['GET','/v1/billing/plans'],
  'billing-usage':['GET','/v1/billing/usage'],
  'billing-orders':['GET','/v1/billing/payments'],
  'billing-start':['POST','/v1/billing/payments'],
  'billing-callback':['POST','/v1/billing/payments/'],
  'billing-plan-update':['PATCH','/v1/admin/billing/plans/'],
  'support-list':['GET','/v1/support/tickets'],
  'support-create':['POST','/v1/support/tickets'],
  'support-detail':['GET','/v1/support/tickets/'],
  'support-edit':['PATCH','/v1/support/tickets/'],
  'support-admin-list':['GET','/v1/admin/support/tickets'],
  'support-respond':['POST','/v1/admin/support/tickets/'],
  'review-consultation':['POST','/v1/reviews/consultation'],
  'review-package':['GET','/v1/reviews/'],
  'review-audio':['GET','/v1/reviews/'],
  'review-audio-publish':['POST','/v1/specialist/reviews/'],
  'review-audio-mp3':['POST','/v1/specialist/reviews/'],
  'review-audio-m4a':['POST','/v1/specialist/reviews/'],
  'review-audio-ogg':['POST','/v1/specialist/reviews/'],
  'review-audio-wav':['POST','/v1/specialist/reviews/'],
  'assessment-hub':['GET','/v1/assessments/hub'],
  'assessment-chat':['POST','/v1/assessments/chat'],
  'coach-assessment':['POST','/v1/coach/assessments'],
  'assessment-categories':['PUT','/v1/admin/assessment-categories'],
  'review-request':['POST','/v1/reviews/request'],
  'review-my':['GET','/v1/reviews/my'],
  'review-consent':['POST','/v1/reviews/'],
  'review-queue':['GET','/v1/specialist/reviews'],
  'review-detail':['GET','/v1/specialist/reviews/'],
  'review-claim':['POST','/v1/specialist/reviews/'],
  'review-decision':['POST','/v1/specialist/reviews/'],
  'admin-overview':['GET','/v1/admin/overview'],
  'admin-users':['GET','/v1/admin/users'],
  'admin-user-update':['PATCH','/v1/admin/users/'],
  'admin-settings-read':['GET','/v1/admin/settings'],
  'admin-settings-save':['PUT','/v1/admin/settings'],
  'hr-report':['GET','/v1/hr/report'],
} as const;
export type CoachOperation=keyof typeof coachRoutes;

export function validSupportQuery(query:URLSearchParams):boolean{
  return [...query].every(([key,value])=>query.getAll(key).length===1&&(
    key==='status'?['open','in_progress','resolved'].includes(value):
    key==='offset'?/^\d{1,6}$/.test(value)&&Number(value)<=100000:false
  ));
}

export function validAssessmentHubQuery(query:URLSearchParams):boolean{
  return [...query].every(([key,value])=>query.getAll(key).length===1&&(
    key==='category'?Array.from(value).length<=100&&!value.includes('\0'):
    key==='status'?['draft','submitted','not_started'].includes(value):
    key==='limit'?/^\d{1,3}$/.test(value)&&Number(value)>=1&&Number(value)<=100:
    key==='offset'?/^\d{1,6}$/.test(value)&&Number(value)<=100000:false
  ));
}

export function validQaBankQuery(query:URLSearchParams):boolean{
  return [...query].every(([key,value])=>query.getAll(key).length===1&&(
    key==='q'?Array.from(value).length<=200&&!value.includes('\0'):
    key==='limit'?/^\d{1,3}$/.test(value)&&Number(value)>=1&&Number(value)<=100:
    key==='offset'?/^\d{1,6}$/.test(value)&&Number(value)<=100000:false
  ));
}

export function validLedgerQuery(operation:CoachOperation,query:URLSearchParams):boolean{
  if(operation==='ledger-monthly')return query.size===1&&/^\d{4}-(0[1-9]|1[0-2])$/.test(query.get('month')??'');
  if(operation!=='ledger-list')return query.size===0;
  return [...query].every(([key,value])=>query.getAll(key).length===1&&(
    key==='source'?['manual','tabular_import','sms_paste'].includes(value):
    key==='direction'?['income','expense'].includes(value):
    key==='category'?value.length<=100&&!value.includes('\0'):
    key==='from'||key==='to'?/^\d{4}-\d{2}-\d{2}(?:T[0-9:.+-]{5,30}Z?)?$/.test(value):
    key==='limit'?/^\d{1,3}$/.test(value)&&Number(value)>=1&&Number(value)<=250:
    key==='offset'?/^\d{1,10}$/.test(value)&&Number(value)<=2**31-1:false
  ));
}

export async function productRequest(
  operation:'create-conversation'|'folders'|'folder-mutation'|'history'|'sidebar'|'soft-delete'|'cancel'|'revoke'|'messages'|'status'|'engine-status'|'retrieved-sources'|'live-result'|'daily-quota'|'send'|'session-devices'|'session-device-action'|CoachOperation,active:TrustedActive,
  query='',operationId='',rawBody='',multipart?:{bytes:Uint8Array;contentType:string}):Promise<ProductReply>{
  if(!/^[A-Za-z0-9_-]{43,256}$/.test(active.sessionVerifier)||
     !/^[A-Za-z0-9_-]{1,128}$/.test(active.ownerId)||
     !Number.isSafeInteger(active.epoch)||active.epoch<0||
     !Number.isSafeInteger(active.generation)||active.generation<0)deny();
  const coach=Object.hasOwn(coachRoutes,operation)?coachRoutes[operation as CoachOperation]:undefined;
  const coachWrite=coach&&coach[0]!=='GET'&&coach[0]!=='DELETE';
  const isLedgerFile=operation.startsWith('ledger-tabular-');
  const isDocumentUpload=operation==='document-upload'||isLedgerFile;
  const audioFormat=/^review-audio-(mp3|m4a|ogg|wav)$/.exec(operation)?.[1] as keyof typeof consultationAudioTypes|undefined;
  const isAudioUpload=Boolean(audioFormat);
  if(isAudioUpload&&(!multipart||multipart.contentType!==consultationAudioTypes[audioFormat!]||
    !multipart.bytes.length||multipart.bytes.length>CONSULTATION_MAX_AUDIO||rawBody))deny();
  if(isDocumentUpload?(!multipart||!validMultipart(multipart.contentType)||!multipart.bytes.length||
    multipart.bytes.length>(isLedgerFile?LEDGER_MAX_MULTIPART:DOCUMENT_MAX_MULTIPART)||Boolean(rawBody)):Boolean(multipart)&&!isAudioUpload)deny();
  const packVersionAction=/^admin-pack-(update|validate|publish|archive|export)$/.exec(operation)?.[1];
  const reviewAction=/^review-(consent|detail|claim|decision|package|audio|audio-publish)$/.exec(operation)?.[1];
  const enrichmentAction=/^enrichment-(review|approve|publish|rollback|export)$/.exec(operation)?.[1];
  const enrichmentItem=Boolean(enrichmentAction)||operation==='enrichment-edit'||operation==='enrichment-queue-status';
  const worksheetItem=operation==='worksheet-update'||operation==='worksheet-actions';
  const documentItem=/^document-(detail|delete|edit|confirm|discard)$/.test(operation);
  const billingSupportItem=/^(?:billing-callback|support-(?:detail|edit|respond))$/.test(operation);
  const coachId=billingSupportItem||enrichmentItem||worksheetItem||documentItem||operation==='ledger-update'||operation==='ledger-delete'?/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/:reviewAction||isAudioUpload?/^CASE-[A-F0-9]{32}$/:packVersionAction?/^[1-9][0-9]{0,18}$/:operation==='assessment-pack'?/^[a-z0-9][a-z0-9_-]{0,47}$/:operation==='actions-update'?/^[a-f0-9]{32}$/:
    operation==='admin-user-update'?/^[A-Za-z0-9_-]{1,128}$/:operation==='billing-plan-update'?/^(?:basic|education|consultation|professional|organization)$/:/^$/;
  const coachQuery=operation==='coach-turn-history'?/^\?conversation_id=[A-Za-z0-9_-]{1,64}&message_ids=[A-Za-z0-9_-]{1,64}(?:%2C[A-Za-z0-9_-]{1,64}){0,99}$/:
    operation==='coach-turn-status'?/^\?idempotency_key=[A-Za-z0-9_-]{1,128}$/:
    operation==='admin-users'?/^(?:\?cursor=[A-Za-z0-9_-]{1,128})?$/:
    operation==='worksheet-list'?/^(?:\?worksheet_type=(?:purchase_filter|investment_charter|risk_insurance_checklist|money_beliefs))?$/:
    operation==='review-queue'?/^(?:\?(?:status=(?:pending|in_review|approved|needs_clarification|closed)(?:&priority=(?:normal|high|urgent))?|priority=(?:normal|high|urgent)))?$/:
    operation==='hr-report'?/^(?:\?org=[a-z0-9][a-z0-9-]{0,62})?$/:
    /^assessment-(active|draft|save|submit)$/.test(operation)?/^(?:\?pack_code=[a-z0-9][a-z0-9_-]{0,47})?$/:/^$/;
  const queryAllowed=operation.startsWith('ledger-')
    ?validLedgerQuery(operation as CoachOperation,new URLSearchParams(query))
    :operation==='qa-bank'?validQaBankQuery(new URLSearchParams(query)):operation==='assessment-hub'?validAssessmentHubQuery(new URLSearchParams(query)):
      operation==='support-list'||operation==='support-admin-list'?validSupportQuery(new URLSearchParams(query)):coachQuery.test(query);
  if(coach&&(!queryAllowed||!coachId.test(operationId)||
    (coachWrite&&!isDocumentUpload&&!isAudioUpload?!rawBody||Buffer.byteLength(rawBody)>(operation.startsWith('ledger-sms-')?LEDGER_MAX_SMS_JSON:operation==='document-edit'?350_000:operation.startsWith('enrichment-')?256_000:operation.startsWith('admin-pack-')||operation.startsWith('worksheet-')||operation==='memar-profile-save'||operation==='profile-save'?60_000:operation==='review-decision'||operation==='review-consultation'?20_000:operation.startsWith('support-')?8192:operation==='assessment-save'&&query?16_000:4096):Boolean(rawBody))))deny();
  const isCreate=operation==='create-conversation';
  if(isCreate&&(!stagingRequested()||!/^\?folder=[0-9a-f]{32}$/.test(query)||operationId||
     !rawBody||Buffer.byteLength(rawBody)>1024))deny();
  const isFolders=operation==='folders',isFolderMutation=operation==='folder-mutation';
  if((isFolders||isFolderMutation)&&(query||operationId||
     (isFolderMutation?!rawBody||Buffer.byteLength(rawBody)>1024:Boolean(rawBody))))deny();
  const isList=operation==='history',isRevoke=operation==='revoke';
  const isMessages=operation==='messages',isStatus=operation==='status';
  const isEngineStatus=operation==='engine-status';
  const isSources=operation==='retrieved-sources';
  const isLiveResult=operation==='live-result';
  if(isLiveResult&&(!stagingRequested()||stagingProfile().send_mode!=='LIVE_DISPATCH'))deny();
  const isSend=operation==='send', isQuota=operation==='daily-quota';
  const isDevices=operation==='session-devices', isDeviceAction=operation==='session-device-action';
  if((isDevices||isDeviceAction)&&(!stagingRequested()||query||operationId||
     (isDeviceAction?!rawBody||Buffer.byteLength(rawBody)>1024:Boolean(rawBody))))deny();
  if(isQuota&&(!stagingRequested()||query||operationId||rawBody))deny();
  const paging=/^\?limit=(?:[1-9][0-9]?|100)(?:&cursor=[A-Za-z0-9_-]{1,512})?$/;
  const statusQuery=/^\?requested_conversation_id=(?:[A-Za-z0-9_-]{0,64})&client_message_id=[A-Za-z0-9_-]{1,64}&idempotency_key=[A-Za-z0-9_-]{8,128}$/;
  const validId=/^[A-Za-z0-9_-]{1,64}$/;
  const isCancel=operation==='cancel';
  const isDelete=operation==='soft-delete',isSidebar=operation==='sidebar';
  const listPaging=/^\?limit=(?:[1-9][0-9]?|100)(?:&cursor=[A-Za-z0-9_-]{1,512})?(?:&view=(?:active(?:&folder=(?:-|[0-9a-f]{32}))?|archived))?$/;
  if(isSidebar&&(query||!validId.test(operationId)||!rawBody||Buffer.byteLength(rawBody)>1024))deny();
  if(isDelete&&(query||!validId.test(operationId)||rawBody))deny();
  if(isList&&(!listPaging.test(query)||operationId||rawBody))deny();
  if(isRevoke&&(query||rawBody||!/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(operationId)))deny();
  if(isMessages&&(!paging.test(query)||!validId.test(operationId)||rawBody))deny();
  if((isStatus||isEngineStatus||isSources||isLiveResult||isCancel)&&(!statusQuery.test(query)||operationId||rawBody))deny();
  if(isSend&&((query&&!/^\?retry=[A-Za-z0-9_-]{1,64}$/.test(query))||operationId||!rawBody||
      Buffer.byteLength(rawBody,'utf8')>8192||
      (stagingRequested()?!stagingSendEnabled():
        process.env.AUTH_CI_PRODUCT_CHAT_MODE!=='NO_DISPATCH_ONLY')))deny();
  const c=await privateConfig();
  const packActionSuffix=packVersionAction&&packVersionAction!=='update'?'/'+packVersionAction:'';
  const reviewSuffix=reviewAction&&reviewAction!=='detail'?'/'+reviewAction:'';
  const rawPath=coach?coach[1]+operationId+packActionSuffix+reviewSuffix+(operation==='billing-callback'?'/callback':operation==='support-respond'?'/response':'')+(audioFormat?'/audio/'+audioFormat:'')+(enrichmentAction?'/'+enrichmentAction:'')+(operation==='document-confirm'?'/confirm':operation==='document-discard'?'/discard':'')+(operation==='worksheet-actions'?'/to-actions':''):isFolders||isFolderMutation?'/v1/folders':isDevices||isDeviceAction?'/v1/session-devices':isQuota?'/v1/daily-quota':isList||isCreate?'/v1/conversations':
    isRevoke?'/internal/auth/session/v1/revoke-one':
    isDelete||isSidebar?'/v1/conversations/'+operationId+'/'+operation:
    isMessages?'/v1/conversations/'+operationId+'/messages':
    isCancel?'/v1/message-requests/cancel':
    isStatus?'/v1/message-requests/status':
    isEngineStatus?'/v1/message-requests/engine-status':
    isLiveResult?'/v1/message-requests/live-result':
    isSources?'/v1/message-requests/retrieved-sources':'/v1/messages';
  const rawQuery=(coach||isCreate||isList||isMessages||isStatus||isEngineStatus||isSources||isLiveResult||isCancel||isSend)?query.slice(1):'';
  const method=coach?.[0]??((isCreate||isFolderMutation||isRevoke||isSend||isDeviceAction||isDelete||isSidebar||isCancel)?'POST':'GET');
  const body=multipart?Buffer.from(multipart.bytes):isRevoke?Buffer.from(JSON.stringify({operation_id:operationId})):
    coachWrite||isCreate||isFolderMutation||isSend||isDeviceAction||isSidebar?Buffer.from(rawBody,'utf8'):Buffer.alloc(0);
  const documentDigest=isDocumentUpload||operation==='document-edit'||isAudioUpload||operation==='review-consultation';
  const contentType=multipart?.contentType??'application/json';
  const signedBody=documentDigest?
    signedDocumentBody(body,contentType):body;
  const now=Math.floor(Date.now()/1000);
  const claims={
    iss:c.issuer,aud:c.audience,iat:now,nbf:now,exp:now+25,
    jti:randomBytes(24).toString('base64url'),method,
    raw_path_sha256:sha(rawPath),raw_query_sha256:sha(rawQuery),
    body_sha256:sha(signedBody),body_len:signedBody.length,
    session_ref:active.sessionVerifier,owner_id:active.ownerId,
    epoch:active.epoch,generation:active.generation,
    ...((isSend||isQuota)&&stagingRequested()&&stagingProfile().send_mode==='LIVE_DISPATCH'&&
      active.accountKeys?.length&&active.accountKeys.length<=2&&active.accountKeys.every(k=>/^[a-f0-9]{64}$/.test(k))
      ?{account_keys:active.accountKeys}:{}),
  };
  const tokenInput=b64({typ:'JWT',alg:'RS256',kid:c.kid})+'.'+b64(claims);
  const token=tokenInput+'.'+sign('RSA-SHA256',
    Buffer.from(tokenInput,'ascii'),createPrivateKey(c.signKey)).toString('base64url');
  if(token.length>4096)deny();
  return new Promise<ProductReply>((resolve,reject)=>{
    let finished=false;
    let req:ClientRequest|undefined,res:IncomingMessage|undefined;
    const settle=(value?:ProductReply)=>{
      if(finished)return;
      finished=true;clearTimeout(timer);
      if(!value?.stream){req?.destroy();res?.destroy();}
      if(value)resolve(value);else reject(new Error('DEMO_PRODUCT_PRIVATE_API_UNAVAILABLE'));
    };
    const timer=setTimeout(()=>settle(),isDocumentUpload||isAudioUpload?35_000:operation==='enrichment-generate'||operation==='billing-start'||operation==='billing-callback'?25_000:coach||isDevices||isDeviceAction?8_000:240_000);
    try{
      req=httpsRequest({hostname:c.endpoint.hostname,port:c.endpoint.port,
        method,path:rawPath+query,ca:c.ca,cert:c.cert,key:c.key,
        rejectUnauthorized:true,agent:false,minVersion:'TLSv1.2',
        headers:{
          Authorization:'BFF-Assertion '+token,
          ...(method!=='GET'?{'Content-Type':contentType}:{}),
          ...(documentDigest?{'X-Document-Body':'sha256-v1'}:{}),
          'Content-Length':String(body.length),
        }},response=>{
        res=response;
        if(finished){response.destroy();return;}
        if((response.statusCode??0)>=300&&(response.statusCode??0)<400){settle();return;}
        const metadata={
          status:response.statusCode??0,
          ...(typeof response.headers['x-chat-error-code']==='string'&&
            /^(TIMEOUT|UNUSABLE_RESPONSE|TEMPORARY_UNAVAILABLE|QUOTA_OR_SESSION_EXPIRED|NOT_IN_SOURCES)$/.test(response.headers['x-chat-error-code'])
            ?{errorCode:response.headers['x-chat-error-code']}:{}),
          ...(response.statusCode===401&&response.headers['x-product-session-invalid']==='1'
            ?{sessionInvalid:true as const}:{}),
          ...(response.statusCode===503&&typeof response.headers['retry-after']==='string'&&
            /^[1-9][0-9]{0,3}$/.test(response.headers['retry-after'])&&
            Number(response.headers['retry-after'])<=3600?{retryAfter:response.headers['retry-after']}:{}),
          ...((isList||isMessages||isStatus)?{correlation:historyCorrelation(response.headers['x-request-id'],response.headers['x-trace-id'])}:{}),
        };
        if(metadata.status===200&&operation==='review-audio'){
          const contentType=response.headers['content-type'];
          if(typeof contentType!=='string'||!Object.values(consultationAudioTypes).some(type=>type===contentType)){
            settle();return;
          }
          response.setTimeout(240_000,()=>response.destroy(new Error('HISTORY_RESPONSE_TIMEOUT')));
          settle({...metadata,body:'',contentType,stream:streamProductHistory(response)});
          return;
        }
        if((metadata.status===200||(metadata.status===201&&operation==='enrichment-create'))&&(operation.startsWith('enrichment-')||operation==='qa-bank'||isList||isMessages||operation.startsWith('document-')||operation.startsWith('ledger-')||operation==='admin-pack-list'||
          operation==='billing-orders'||operation==='support-list'||operation==='support-admin-list'||operation==='assessment-hub'||operation==='review-package'||operation==='assessment-packs'||operation==='assessment-pack'||operation==='review-queue'||operation==='review-my'||operation==='review-detail'||operation==='worksheet-list'||operation==='memar-summary'||operation==='memar-profile-save')){
          response.setTimeout(240_000,()=>response.destroy(new Error('HISTORY_RESPONSE_TIMEOUT')));
          settle({...metadata,body:'',stream:streamProductHistory(response)});
          return;
        }
        const chunks:Buffer[]=[];
        let size=0;
        response.on('data',(chunk:Buffer)=>{
          size+=chunk.length;
          if(size>64*1024)settle();else chunks.push(chunk);
        });
        response.on('end',()=>{if(!finished)settle({...metadata,body:Buffer.concat(chunks).toString('utf8')});});
        response.on('error',()=>settle());
        response.on('aborted',()=>settle());
        response.on('close',()=>{if(!response.complete)settle();});
      });
      req.on('error',()=>settle());
      req.end(body);
    }catch{settle();}
  });
}
