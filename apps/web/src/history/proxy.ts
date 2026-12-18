/**
 * Bounded History proxy for private staging and isolated CI. Used by the Next route and its
 * Node regression tests; no test-only implementation of the forwarding path.
 * The core limits application-collected bytes, not upstream Node/proxy buffers.
 */
import { boundedJsonBody,boundedMultipartBody,boundedAudioBody,hasEmptyBody,LEDGER_MAX_MULTIPART,LEDGER_MAX_SMS_JSON } from './bounded-body.ts';
import {SESSION,appendCookie,cookie,csrf,mutationAllowed,secureBrowser,noStore,publicOrigin} from '../auth/server/initial-browser.ts';
import {getActive,renewActive,revokeAlias} from '../auth/server/initial-store.ts';
import {productRequest,validLedgerQuery,validQaBankQuery,validAssessmentHubQuery,validSupportQuery,type CoachOperation} from '../auth/server/product-session.ts';
import {conformsToProductV1} from './product-validation.ts';
import {stagingRequested,stagingProfile,stagingSendEnabled} from '../auth/server/private-staging.ts';
import {appOnlySendBlocked} from '../ui/runtime-capability.ts';

export function coachOperation(parts:string[],method:string):CoachOperation|undefined{
  if(method==='GET'&&parts.length===3&&parts[0]==='coach'&&parts[1]==='turns'){
    if(parts[2]==='status')return 'coach-turn-status';
    if(parts[2]==='history')return 'coach-turn-history';
  }
  if(parts[0]==='coach'&&method==='POST'){
    if(parts.length===3&&parts[1]==='turns'&&parts[2]==='cancel')return 'coach-turn-cancel';
    if(parts.length===2&&parts[1]==='turns')return 'coach-turn';
    if(parts.length===3&&parts[1]==='events'&&parts[2]==='ingest')return 'coach-event';
  }
  if(parts[0]==='learning'){
    if(parts.length===2&&parts[1]==='preferences')
      return method==='GET'?'learning-preferences-read':method==='POST'?'learning-preferences-save':undefined;
    if(parts.length===1&&method==='GET')return 'learning-read';
    if(parts.length===2&&parts[1]==='courses'&&method==='GET')return 'learning-courses';
    if(parts.length===2&&method==='POST'){
      if(parts[1]==='activity')return 'learning-activity';
      if(parts[1]==='coach')return 'learning-coach';
      if(parts[1]==='quiz')return 'learning-quiz';
      if(parts[1]==='certificate')return 'learning-certificate';
      if(parts[1]==='verify')return 'learning-verify';
    }
    return;
  }
  if(parts[0]==='ledger'){
    if(parts.length===1)return method==='GET'?'ledger-list':method==='POST'?'ledger-create':undefined;
    if(parts.length===2&&parts[1]==='monthly'&&method==='GET')return 'ledger-monthly';
    if(parts.length===2&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(parts[1]))
      return method==='PUT'?'ledger-update':method==='DELETE'?'ledger-delete':undefined;
    if(parts.length===3&&method==='POST'&&(parts[1]==='sms'||parts[1]==='tabular')&&
       (parts[2]==='preview'||parts[2]==='confirm'))return `ledger-${parts[1]}-${parts[2]}`;
    return;
  }
  if(parts[0]==='documents'){
    if(parts.length===1&&method==='GET')return 'document-list';
    if(parts.length===2&&parts[1]==='upload'&&method==='POST')return 'document-upload';
    const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
    if(parts.length===2&&uuid.test(parts[1]))
      return method==='GET'?'document-detail':method==='DELETE'?'document-delete':undefined;
    if(parts[1]!=='drafts'||!uuid.test(parts[2]??''))return;
    if(parts.length===3&&method==='PUT')return 'document-edit';
    if(parts.length===4&&method==='POST'&&parts[3]==='confirm')return 'document-confirm';
    if(parts.length===4&&method==='POST'&&parts[3]==='discard')return 'document-discard';
    return;
  }
  if(parts[0]==='profile'&&parts[1]==='memar-summary'&&parts.length===2)
    return method==='GET'?'memar-summary':method==='PUT'?'memar-profile-save':undefined;
  if(parts[0]==='worksheets'){
    if(parts.length===1)return method==='GET'?'worksheet-list':method==='POST'?'worksheet-create':undefined;
    if(!/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(parts[1]??''))return;
    if(parts.length===2&&method==='PUT')return 'worksheet-update';
    if(parts.length===3&&parts[2]==='to-actions'&&method==='POST')return 'worksheet-actions';
    return;
  }
  if(parts.length===1&&parts[0]==='qa-bank'&&method==='GET')return 'qa-bank';
  if(parts[0]==='enrichment'){
    const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
    if(parts.length===2){
      if(parts[1]==='queue'&&method==='GET')return 'enrichment-queue';
      if(parts[1]==='drafts')return method==='GET'?'enrichment-list':method==='POST'?'enrichment-create':undefined;
      if(parts[1]==='generate'&&method==='POST')return 'enrichment-generate';
    }
    if(!uuid.test(parts[2]??''))return;
    if(parts.length===3&&method==='PATCH'){
      if(parts[1]==='queue')return 'enrichment-queue-status';
      if(parts[1]==='drafts')return 'enrichment-edit';
    }
    if(parts.length===4&&parts[1]==='drafts'){
      if(method==='GET'&&parts[3]==='export')return 'enrichment-export';
      if(method==='POST'&&['review','approve','publish','rollback'].includes(parts[3]))
        return 'enrichment-'+parts[3] as CoachOperation;
    }
    return;
  }
  const billingId=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
  if(parts[0]==='billing'){
    if(parts.length===2&&method==='GET'){
      if(parts[1]==='plans')return 'billing-plans';
      if(parts[1]==='usage')return 'billing-usage';
      if(parts[1]==='payments')return 'billing-orders';
    }
    if(parts[1]==='payments'&&method==='POST'){
      if(parts.length===2)return 'billing-start';
      if(parts.length===4&&billingId.test(parts[2])&&parts[3]==='callback')return 'billing-callback';
    }
    return;
  }
  if(parts[0]==='support'&&parts[1]==='tickets'){
    if(parts.length===2)return method==='GET'?'support-list':method==='POST'?'support-create':undefined;
    if(parts.length===3&&billingId.test(parts[2]))
      return method==='GET'?'support-detail':method==='PATCH'?'support-edit':undefined;
    return;
  }
  if(parts[0]==='admin'&&parts[1]==='billing'&&parts[2]==='plans'&&parts.length===4&&method==='PATCH'&&
    /^(?:basic|education|consultation|professional|organization)$/.test(parts[3]))return 'billing-plan-update';
  if(parts[0]==='admin'&&parts[1]==='support'&&parts[2]==='tickets'){
    if(parts.length===3&&method==='GET')return 'support-admin-list';
    if(parts.length===5&&billingId.test(parts[3])&&parts[4]==='response'&&method==='POST')return 'support-respond';
    return;
  }
  if(parts[0]==='reviews'){
    if(parts.length===2&&parts[1]==='consultation'&&method==='POST')return 'review-consultation';
    if(parts.length===3&&/^CASE-[A-F0-9]{32}$/.test(parts[1])&&method==='GET'){
      if(parts[2]==='package')return 'review-package';
      if(parts[2]==='audio')return 'review-audio';
    }
    if(parts.length===2&&parts[1]==='my'&&method==='GET')return 'review-my';
    if(parts.length===2&&parts[1]==='request'&&method==='POST')return 'review-request';
    if(parts.length===3&&/^CASE-[A-F0-9]{32}$/.test(parts[1])&&parts[2]==='consent'&&method==='POST')
      return 'review-consent';
    return;
  }
  if(parts[0]==='specialist'&&parts[1]==='reviews'){
    if(parts.length===2&&method==='GET')return 'review-queue';
    if(!/^CASE-[A-F0-9]{32}$/.test(parts[2]??''))return;
    if(parts.length===3&&method==='GET')return 'review-detail';
    if(parts.length===4&&method==='POST'&&parts[3]==='audio-publish')return 'review-audio-publish';
    if(parts.length===5&&method==='POST'&&parts[3]==='audio'&&['mp3','m4a','ogg','wav'].includes(parts[4]))
      return 'review-audio-'+parts[4] as CoachOperation;
    if(parts.length===4&&method==='POST'&&parts[3]==='claim')return 'review-claim';
    if(parts.length===4&&method==='POST'&&parts[3]==='decision')return 'review-decision';
    return;
  }
  if(parts.length===1&&parts[0]==='profile')
    return method==='GET'?'profile-read':method==='POST'?'profile-save':undefined;
  if(parts.length===1&&parts[0]==='actions')
    return method==='GET'?'actions-read':method==='POST'?'actions-create':undefined;
  if(parts.length===2&&parts[0]==='actions'&&method==='PATCH'&&/^[a-f0-9]{32}$/.test(parts[1]))
    return 'actions-update';
  if(parts.length===1&&parts[0]==='coach-access'&&method==='GET')return 'coach-access';
  if(parts.length===2&&parts[0]==='hr'&&parts[1]==='report'&&method==='GET')return 'hr-report';
  if(parts[0]==='admin'&&parts[1]==='assessment-packs'){
    if(parts.length===2)return method==='GET'?'admin-pack-list':method==='POST'?'admin-pack-create':undefined;
    if(parts.length===3&&parts[2]==='import'&&method==='POST')return 'admin-pack-import';
    if(!/^[1-9][0-9]{0,18}$/.test(parts[2]??''))return;
    if(parts.length===3&&method==='PUT')return 'admin-pack-update';
    if(parts.length===4&&method==='GET'&&parts[3]==='export')return 'admin-pack-export';
    if(parts.length===4&&method==='POST'&&['validate','publish','archive'].includes(parts[3]))
      return 'admin-pack-'+parts[3] as CoachOperation;
    return;
  }
  if(parts.length===2&&parts[0]==='admin'&&parts[1]==='assessment-categories'&&method==='PUT')return 'assessment-categories';
  if(parts.length===2&&parts[0]==='coach'&&parts[1]==='assessments'&&method==='POST')return 'coach-assessment';
  if(parts[0]==='admin'){
    if(parts.length===3&&parts[1]==='users'&&method==='PATCH'&&/^[A-Za-z0-9_-]{1,128}$/.test(parts[2]))
      return 'admin-user-update';
    if(parts.length!==2)return;
    if(parts[1]==='overview'&&method==='GET')return 'admin-overview';
    if(parts[1]==='users'&&method==='GET')return 'admin-users';
    if(parts[1]==='settings')return method==='GET'?'admin-settings-read':method==='PUT'?'admin-settings-save':undefined;
    return;
  }
  if(parts[0]==='assessments'&&parts[1]==='packs'&&method==='GET'){
    if(parts.length===2)return 'assessment-packs';
    if(parts.length===3&&/^[a-z0-9][a-z0-9_-]{0,47}$/.test(parts[2]))return 'assessment-pack';
  }
  if(parts.length!==2||parts[0]!=='assessments')return;
  if(parts[1]==='hub'&&method==='GET')return 'assessment-hub';
  if(parts[1]==='chat'&&method==='POST')return 'assessment-chat';
  if(parts[1]==='active'&&method==='GET')return 'assessment-active';
  if(parts[1]==='draft')return method==='GET'?'assessment-draft':method==='PUT'?'assessment-save':undefined;
  if(parts[1]==='submit'&&method==='POST')return 'assessment-submit';
}

const allowed=(parts:string[],method:string):boolean=>
  (parts.length===1&&['conversations','folders'].includes(parts[0])&&['GET','POST'].includes(method))||
  (parts.length===1&&parts[0]==='messages'&&method==='POST')||
  (parts.length===1&&parts[0]==='daily-quota'&&method==='GET')||
  (parts.length===2&&parts[0]==='message-requests'&&parts[1]==='cancel'&&method==='POST')||
  (parts.length===2&&parts[0]==='message-requests'&&
    ['status','engine-status','retrieved-sources','live-result'].includes(parts[1])&&method==='GET')||
  (parts.length===3&&parts[0]==='conversations'&&/^[A-Za-z0-9_-]{1,64}$/.test(parts[1])&&
    ((parts[2]==='messages'&&method==='GET')||(['soft-delete','sidebar'].includes(parts[2])&&method==='POST')));

export async function forwardHistoryProxy(request:Request,path:string[]):Promise<Response>{
  const coach=coachOperation(path,request.method);
  if(!coach&&!allowed(path,request.method))return new Response(null,{status:404});
  const liveResult=path.length===2&&path[0]==='message-requests'&&path[1]==='live-result';
  const cancelling=path[0]==='message-requests'&&path[1]==='cancel';
  const deleting=path.length===3&&path[2]==='soft-delete';
  const folders=path.length===1&&path[0]==='folders';
  const folderMutation=folders&&request.method==='POST';
  const sidebar=path.length===3&&path[2]==='sidebar';
  const quota=path.length===1&&path[0]==='daily-quota';
  if(liveResult||quota){
    try{
      if(!stagingRequested()||stagingProfile().send_mode!=='LIVE_DISPATCH'||
         appOnlySendBlocked(process.env.PHASE3_APP_MODE))return new Response(null,{status:404,headers:noStore});
    }catch{return new Response(null,{status:503,headers:noStore});}
  }
  // App-only is a policy fence, not a display flag. Reject Send before body
  // read, upstream calls, durable T1/T2 reservation or any engine dispatch.
  // This check wins over CI stubs, private staging and legacy loopback proxy.
  if(appOnlySendBlocked(process.env.PHASE3_APP_MODE)&&
     request.method==='POST'&&path.length===1&&path[0]==='messages')
    return Response.json({error:'ENGINE_NOT_AVAILABLE'},{
      status:503,headers:{'Cache-Control':'no-store'}
    });
  // Authenticated path. No browser-selected owner, upstream, or
  // synthetic fallback. The API independently fences the signed session.
  if(process.env.AUTH_CI_LOGIN_MODE==='true'||stagingRequested()){
    if(!secureBrowser(request))return new Response(null,{status:503,headers:noStore});
    const handle=cookie(request,SESSION);
    const active=handle?await getActive(handle).catch(()=>undefined):null;
    if(active===undefined)
      return Response.json({error:'SIGNED_PRODUCT_API_UNAVAILABLE'},{status:503,headers:{...noStore,'X-Chat-Error-Code':'TEMPORARY_UNAVAILABLE'}});
    if(!active)
      return Response.json({error:'AUTH_REQUIRED'},{status:401,headers:{...noStore,'X-Chat-Error-Code':'QUOTA_OR_SESSION_EXPIRED'}});
    if(!stagingRequested()&&process.env.AUTH_CI_DEMO_MODE!=='true')
      return Response.json({error:'SIGNED_PRODUCT_API_NOT_WIRED'},
        {status:503,headers:noStore});
    const query=new URL(request.url).searchParams;
    const listed=path.length===1&&path[0]==='conversations'&&request.method==='GET';
    const thread=path.length===3&&path[0]==='conversations'&&path[2]==='messages'&&request.method==='GET';
    const status=path.length===2&&path[0]==='message-requests'&&path[1]==='status'&&request.method==='GET';
    const engineStatus=path.length===2&&path[0]==='message-requests'&&
      path[1]==='engine-status'&&request.method==='GET';
    const sources=path.length===2&&path[0]==='message-requests'&&
      path[1]==='retrieved-sources'&&request.method==='GET';
    const send=path.length===1&&path[0]==='messages'&&request.method==='POST';
    const create=stagingRequested()&&path.length===1&&path[0]==='conversations'&&request.method==='POST';
    if(!(coach||create||folders||listed||thread||status||engineStatus||sources||liveResult||send||quota||deleting||sidebar||cancelling))
      return Response.json({error:'PRODUCT_ROUTE_NOT_AVAILABLE'},{status:503,headers:noStore});
    if(send&&(stagingRequested()?!stagingSendEnabled():
      process.env.AUTH_CI_PRODUCT_CHAT_MODE!=='NO_DISPATCH_ONLY'))
      return Response.json({error:'LIVE_RUNNER_NOT_APPROVED'},
        {status:503,headers:noStore});
    if(cancelling&&(!handle||
       !mutationAllowed(request,request.headers.get('x-csrf-token')??'',csrf(handle))))
      return new Response(null,{status:403,headers:noStore});
    if(cancelling&&!await hasEmptyBody(request))return new Response(null,{status:422,headers:noStore});
    let signedQuery='',rawBody='';
    let multipart:{bytes:Uint8Array;contentType:string}|undefined;
    if(coach){
      if(coach==='coach-turn-status'&&query.size!==1)return new Response(null,{status:422,headers:noStore});
      if(coach==='coach-turn-history'){
        const id=query.get('conversation_id'),ids=query.get('message_ids')?.split(',')??[];
        if(query.size!==2||!id||!/^[A-Za-z0-9_-]{1,64}$/.test(id)||ids.length<1||ids.length>100||
           new Set(ids).size!==ids.length||ids.some(mid=>!/^[A-Za-z0-9_-]{1,64}$/.test(mid)))
          return new Response(null,{status:422,headers:noStore});
        signedQuery='?'+new URLSearchParams({conversation_id:id,message_ids:ids.join(',')});
      }else if(coach.startsWith('ledger-')){
        if(!validLedgerQuery(coach,query))return new Response(null,{status:422,headers:noStore});
        if(query.size)signedQuery='?'+query.toString();
      }else if(coach==='support-list'||coach==='support-admin-list'){
        if(!validSupportQuery(query))return new Response(null,{status:422,headers:noStore});
        if(query.size)signedQuery='?'+query.toString();
      }else if(coach==='assessment-hub'){
        if(!validAssessmentHubQuery(query))return new Response(null,{status:422,headers:noStore});
        if(query.size)signedQuery='?'+query.toString();
      }else if(coach==='qa-bank'){
        if(!validQaBankQuery(query))return new Response(null,{status:422,headers:noStore});
        if(query.size)signedQuery='?'+query.toString();
      }else if(coach==='worksheet-list'){
        const kind=query.get('worksheet_type');
        if(query.size!==Number(kind!==null)||kind!==null&&
           !['purchase_filter','investment_charter','risk_insurance_checklist','money_beliefs'].includes(kind))
          return new Response(null,{status:422,headers:noStore});
        if(kind!==null)signedQuery='?worksheet_type='+kind;
      }else if(coach==='review-queue'){
        const status=query.get('status'),priority=query.get('priority');
        if(query.size!==Number(status!==null)+Number(priority!==null)||
           status!==null&&!['pending','in_review','approved','needs_clarification','closed'].includes(status)||
           priority!==null&&!['normal','high','urgent'].includes(priority))
          return new Response(null,{status:422,headers:noStore});
        const fields=[status===null?'':'status='+status,priority===null?'':'priority='+priority].filter(Boolean);
        if(fields.length)signedQuery='?'+fields.join('&');
      }else if(query.size){
        const field=coach==='coach-turn-status'?'idempotency_key':coach==='hr-report'?'org':coach==='admin-users'?'cursor':
          /^assessment-(active|draft|save|submit)$/.test(coach)?'pack_code':null;
        const value=field?query.get(field):null;
        if(query.size!==1||!value||
          !(field==='org'?/^[a-z0-9][a-z0-9-]{0,62}$/:
            field==='pack_code'?/^[a-z0-9][a-z0-9_-]{0,47}$/:/^[A-Za-z0-9_-]{1,128}$/).test(value))
          return new Response(null,{status:422,headers:noStore});
        signedQuery='?'+field+'='+value;
      }
      if(request.method!=='GET'){
        if(!handle||!mutationAllowed(request,request.headers.get('x-csrf-token')??'',csrf(handle)))
          return new Response(null,{status:403,headers:noStore});
        if(/^review-audio-(mp3|m4a|ogg|wav)$/.test(coach)){
          const bounded=await boundedAudioBody(request,path[4] as 'mp3'|'m4a'|'ogg'|'wav');
          if(!bounded.ok)return new Response(null,{status:bounded.status,headers:noStore});
          multipart={bytes:bounded.bytes,contentType:request.headers.get('content-type')??''};
        }else if(coach==='document-upload'||coach.startsWith('ledger-tabular-')){
          const bounded=await boundedMultipartBody(request,coach==='document-upload'?undefined:LEDGER_MAX_MULTIPART);
          if(!bounded.ok)return new Response(null,{status:bounded.status,headers:noStore});
          multipart={bytes:bounded.bytes,contentType:request.headers.get('content-type')??''};
        }else if(request.method==='DELETE'){
          if(!await hasEmptyBody(request))return new Response(null,{status:422,headers:noStore});
        }else{
          const limit=coach.startsWith('ledger-sms-')?LEDGER_MAX_SMS_JSON:coach==='document-edit'?350_000:coach.startsWith('enrichment-')?256_000:
            coach.startsWith('admin-pack-')||coach.startsWith('worksheet-')||coach==='memar-profile-save'||coach==='profile-save'?60_000:
            coach==='review-decision'||coach==='review-consultation'?20_000:coach.startsWith('support-')?8192:coach==='assessment-save'&&signedQuery?16_000:4096;
          const bounded=await boundedJsonBody(request,limit);
          if(!bounded.ok)return new Response(null,{status:bounded.status,headers:noStore});
          try{rawBody=new TextDecoder('utf-8',{fatal:true}).decode(bounded.bytes);}
          catch{return new Response(null,{status:422,headers:noStore});}
        }
      }else if(!await hasEmptyBody(request))return new Response(null,{status:422,headers:noStore});
    }else if(listed||thread){
      if([...query.keys()].some(k=>!(listed?['limit','cursor','view','folder']:['limit','cursor']).includes(k)||
         query.getAll(k).length!==1))
        return new Response(null,{status:422,headers:noStore});
      const limit=query.get('limit')??'20',cursor=query.get('cursor'),view=query.get('view'),folder=query.get('folder');
      if(!/^(?:[1-9][0-9]?|100)$/.test(limit)||
         (cursor!==null&&!/^[A-Za-z0-9_-]{1,512}$/.test(cursor))||
         (view!==null&&view!=='active'&&view!=='archived')||
         (folder!==null&&(view!=='active'||!/^(?:-|[0-9a-f]{32})$/.test(folder))))
        return new Response(null,{status:422,headers:noStore});
      signedQuery='?limit='+limit+(cursor===null?'':'&cursor='+cursor)+(view===null?'':'&view='+view)+(folder===null?'':'&folder='+folder);
    }else if(status||engineStatus||sources||liveResult||cancelling){
      const keys=['requested_conversation_id','client_message_id','idempotency_key'];
      if([...query.keys()].some(k=>!keys.includes(k)||query.getAll(k).length!==1)||
         keys.some(k=>!query.has(k)))
        return new Response(null,{status:422,headers:noStore});
      const original=query.get('requested_conversation_id')??'';
      const client=query.get('client_message_id')??'';
      const key=query.get('idempotency_key')??'';
      if(!/^[A-Za-z0-9_-]{0,64}$/.test(original)||
         !/^[A-Za-z0-9_-]{1,64}$/.test(client)||
         !/^[A-Za-z0-9_-]{8,128}$/.test(key))
        return new Response(null,{status:422,headers:noStore});
      signedQuery='?requested_conversation_id='+original+
        '&client_message_id='+client+'&idempotency_key='+key;
    }else if(deleting||sidebar||folderMutation||create){
      const folder=query.get('folder');
      if((create?(query.size!==1||!folder||!/^[0-9a-f]{32}$/.test(folder)):query.size!==0)||!handle||!mutationAllowed(request,request.headers.get('x-csrf-token')??'',csrf(handle)))
        return new Response(null,{status:403,headers:noStore});
      if(deleting){
        if(!await hasEmptyBody(request))return new Response(null,{status:422,headers:noStore});
      }else{
        if(!request.headers.get('content-type')?.startsWith('application/json'))
          return new Response(null,{status:415,headers:noStore});
        const bounded=await boundedJsonBody(request,1024);
        if(!bounded.ok)return new Response(null,{status:bounded.status,headers:noStore});
        try{rawBody=new TextDecoder('utf-8',{fatal:true}).decode(bounded.bytes);}
        catch{return new Response(null,{status:422,headers:noStore});}
        if(create)signedQuery='?folder='+folder;
      }
    }else if(quota||folders){
      if(query.size!==0)return new Response(null,{status:422,headers:noStore});
    }else{
      const retry=query.get('retry');
      if((query.size!==0&&(!send||query.size!==1||!retry||!/^[A-Za-z0-9_-]{1,64}$/.test(retry)))||
         request.headers.get('origin')!==publicOrigin()||
         request.headers.get('sec-fetch-site')!=='same-origin'||
         !request.headers.get('content-type')?.startsWith('application/json'))
        return new Response(null,{status:403,headers:noStore});
      const bounded=await boundedJsonBody(request);
      if(!bounded.ok)return new Response(null,{status:bounded.status,headers:noStore});
      try{
        rawBody=new TextDecoder('utf-8',{fatal:true}).decode(bounded.bytes);
        const value:unknown=JSON.parse(rawBody);
        if(!conformsToProductV1(value,'send_message_request'))
          return new Response(null,{status:422,headers:noStore});
      }catch{return new Response(null,{status:422,headers:noStore});}
      if(retry)signedQuery='?retry='+retry;
    }
    try{
      const operation=coach??(folders?(folderMutation?'folder-mutation':'folders'):cancelling?'cancel':deleting?'soft-delete':sidebar?'sidebar':create?'create-conversation':quota?'daily-quota':listed?'history':thread?'messages':
        liveResult?'live-result':engineStatus?'engine-status':sources?'retrieved-sources':status?'status':'send');
      const actual=await productRequest(
        operation,active,signedQuery,coach==='billing-plan-update'||coach==='support-respond'?path[3]:
          coach==='billing-callback'||coach==='support-detail'||coach==='support-edit'?path[2]:coach==='document-detail'||coach==='document-delete'||coach==='ledger-update'||coach==='ledger-delete'?path[1]:
          coach&&/^document-(edit|confirm|discard)$/.test(coach)?path[2]:coach==='worksheet-update'||coach==='worksheet-actions'?path[1]:coach==='review-consent'||coach==='review-package'||coach==='review-audio'?path[1]:
          coach&&/^review-audio-(publish|mp3|m4a|ogg|wav)$/.test(coach)?path[2]:
          coach&&/^enrichment-(queue-status|edit|review|approve|publish|rollback|export)$/.test(coach)?path[2]:
          coach&&/^review-(detail|claim|decision)$/.test(coach)?path[2]:coach==='admin-user-update'||coach==='assessment-pack'||coach&&/^admin-pack-(update|validate|publish|archive|export)$/.test(coach)?path[2]:
          thread||deleting||sidebar||coach==='actions-update'?path[1]:'',rawBody,multipart);
      if(actual.status===401&&stagingRequested()&&!actual.sessionInvalid)
        return Response.json({error:'SIGNED_PRODUCT_API_UNAVAILABLE'},{status:503,headers:{...noStore,'X-Chat-Error-Code':'TEMPORARY_UNAVAILABLE'}});
      const response=new Response(actual.stream??actual.body,{
        status:actual.status,
        headers:{...noStore,'Content-Type':actual.contentType??'application/json; charset=utf-8',...(actual.contentType?{'X-Content-Type-Options':'nosniff'}:{}),...actual.correlation,...(actual.errorCode?{'X-Chat-Error-Code':actual.errorCode}:{}),...(actual.retryAfter?{'Retry-After':actual.retryAfter}:{})},
      });
      if(handle&&actual.status===401){
        await revokeAlias(handle);
      }else if(handle&&actual.status>=200&&actual.status<300){
        // A store failure cannot replace the receipt for an already committed send.
        const lifetime=await renewActive(handle,active).catch(()=>undefined);
        if(lifetime!==undefined)appendCookie(response,SESSION,handle,lifetime);
      }
      return response;
    }catch{
      return Response.json({error:'SIGNED_PRODUCT_API_UNAVAILABLE'},
        {status:503,headers:{...noStore,'X-Chat-Error-Code':'TEMPORARY_UNAVAILABLE'}});
    }
  }
  // Historical actor-selected CI proxy is not a product/staging fallback.
  // Even when Auth login is misconfigured, demo/chat mode must fail closed.
  if(stagingRequested()||process.env.AUTH_CI_DEMO_MODE==='true'||
     process.env.AUTH_CI_PRODUCT_CHAT_MODE!==undefined)
    return Response.json({error:'PRODUCT_AUTH_REQUIRED'},
      {status:503,headers:noStore});
  if(coach||folders||deleting||sidebar||cancelling)return new Response(null,{status:404,headers:noStore});
  const fixed=process.env.HISTORY_UPSTREAM_ORIGIN;
  // No browser-specified upstream or identity. Closed outside isolated CI.
  if(process.env.CI!=='true'||!fixed||
      !/^http:\/\/127\.0\.0\.1:811[123]$/.test(fixed))
    return Response.json({error:'History unavailable: authentication not configured'},
      {status:503,headers:{'Cache-Control':'no-store'}});
  const target=new URL('/v1/'+path.map(encodeURIComponent).join('/'),fixed);
  const allowedQuery=path[0]==='message-requests'
    ?new Set(['requested_conversation_id','client_message_id','idempotency_key'])
    :new Set(['limit','cursor']);
  for(const [key,value] of new URL(request.url).searchParams){
    if(!allowedQuery.has(key))return new Response(null,{status:422});
    target.searchParams.append(key,value);
  }
  try{
    let body:string|undefined;
    if(request.method==='POST'){
      const bounded=await boundedJsonBody(request);
      if(!bounded.ok)return Response.json({error:'Invalid request body'},
        {status:bounded.status,headers:{'Cache-Control':'no-store'}});
      try{
        body=new TextDecoder('utf-8',{fatal:true}).decode(bounded.bytes);
        const document:unknown=JSON.parse(body);
        if(document===null||typeof document!=='object'||Array.isArray(document))
          throw new Error('JSON object required');
      }catch{
        return Response.json({error:'Invalid request body'},
          {status:422,headers:{'Cache-Control':'no-store'}});
      }
    }
    const upstream=await fetch(target,{
      method:request.method,
      headers:request.method==='POST'?{'content-type':'application/json'}:{},
      body,redirect:'manual',cache:'no-store',signal:request.signal,
    });
    if(upstream.status>=300&&upstream.status<400)throw new Error('Redirect refused');
    return new Response(await upstream.text(),{
      status:upstream.status,
      headers:{'content-type':'application/json; charset=utf-8','Cache-Control':'no-store'},
    });
  }catch{
    return Response.json({error:'History upstream unavailable'},
      {status:503,headers:{'Cache-Control':'no-store'}});
  }
}
