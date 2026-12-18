import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {
 HistoryFailure,newSend,newCreate,mergeUnique,sendMessage,createConversation,
 recoverStatus,recoverLiveResult,conversations,messages,failureLabel,historyErrorCode,requestChatJson,CHAT_CONNECTION_MESSAGE
} from '../../../apps/web/src/history/client.ts';
import {conformsToProductV1} from '../../../apps/web/src/history/product-validation.ts';
import {liveTechnicalFailureLabel} from '../../../apps/web/src/ui/answer-visibility.ts';

// Every negative response is a mutation of a real POSITIVE product.v1 fixture.
const cases=JSON.parse(readFileSync(
 new URL('../../../packages/contracts/fixtures/product.v1.cases.json',import.meta.url),'utf8')).cases;
function valid(name){
 const c=cases.find(x=>x.case_id===name);
 assert.ok(c&&c.expected_valid===true,'Missing positive case '+name);
 const v=structuredClone(c.document);
 assert.ok(conformsToProductV1(v,v.kind),'Shared schema must validate '+name);
 return v;
}
const reply=(v,status=200)=>new Response(JSON.stringify(v),{status,headers:{'content-type':'application/json'}});
async function withFetch(handler,run){
 const prior=globalThis.fetch;globalThis.fetch=handler;
 try{return await run();}finally{globalThis.fetch=prior;}
}
const mutate=(source,fn)=>{const v=structuredClone(source);fn(v);return v;};
const reject=async(action,v)=>withFetch(async()=>reply(v),
 async()=>assert.rejects(action,e=>e instanceof HistoryFailure&&e.reason==='invalid'));
function receipt(req){
 const v=valid('valid_send_message_receipt');
 v.requested_conversation_id=req.requested_conversation_id;
 v.resolved_conversation_id=req.requested_conversation_id??'conv_1';
 v.client_message_id=req.client_message_id;v.idempotency_key=req.idempotency_key;
 return v;
}
function status(req,phase='not_found'){
 const v=valid('valid_history_status_not_found');
 v.requested_conversation_id=req.requested_conversation_id;
 v.client_message_id=req.client_message_id;v.idempotency_key=req.idempotency_key;
 v.status=phase;
 if(phase!=='not_found'){
  v.resolved_conversation_id=req.requested_conversation_id??'conv_1';v.message_id='msg_1';
 }
 if(!['not_found','persisted'].includes(phase)){
  v.attempt_id='attempt_1';v.attempt_request_id='req_attempt_1';
  v.attempt_trace_id='trace_attempt_1';v.reserved_answer_id='ans_1';
 }
 if(phase==='answer_committed'){
  v.answer_id='ans_1';v.answer=valid('valid_answer_unresolved_source');
  v.answer.conversation_id=v.resolved_conversation_id;v.answer.answer_id=v.answer_id;
  v.answer.message_id='msg_2';v.answer.request_id=v.attempt_request_id;
  v.answer.trace_id=v.attempt_trace_id;
 }
 assert.ok(conformsToProductV1(v,'message_request_status'),'Derived valid status '+phase);
 return v;
}
function answeredPage(){
 const v=valid('valid_history_messages_page');
 v.page.limit=2;v.items.push(valid('valid_assistant_message'));
 v.answers.push(valid('valid_answer_unresolved_source'));
 assert.ok(conformsToProductV1(v,'conversation_messages_page'));
 return v;
}
test('durable staging answers may only attach to visible user questions',async()=>{
 const page=answeredPage();
 const question=page.items.find(item=>item.role==='user');
 const assistant=page.items.find(item=>item.role==='assistant');
 const answer={state:'READY',outcome:'ANSWER',claims:[{text:'پاسخ',quote:'نقل‌قول',chunk_id:'internal'}]};
 await withFetch(async()=>reply({...page,staging_live_answers:{[question.message_id]:answer}}),async()=>{
  const result=await messages(page.conversation_id,2);
  assert.deepEqual(result.liveAnswers[question.message_id],answer);
 });
 for(const id of [assistant.message_id,'missing']){
  await reject(()=>messages(page.conversation_id,2),{...page,staging_live_answers:{[id]:answer}});
 }
 await reject(()=>messages(page.conversation_id,2),{...page,staging_live_answers:{
  [question.message_id]:{state:'PENDING',outcome:null,claims:[]}}});
});
test('history HTTP 200 keeps user messages with persisted terminal failure states',async()=>{
 const page=answeredPage();
 const question=page.items.find(item=>item.role==='user');
 for(const state of ['REVIEW_REQUIRED','UNKNOWN']){
  const result={state,outcome:null,claims:[]};
  const body={...page,staging_live_answers:{[question.message_id]:result}};
  await withFetch(async()=>reply(body),async()=>{
   const detail=await messages(page.conversation_id,2);
   assert.equal(detail.items[0].id,question.message_id);
   assert.deepEqual(detail.liveAnswers[question.message_id],result);
  });
  await reject(()=>messages(page.conversation_id,2),{...body,staging_live_answers:{
   [question.message_id]:{...result,claims:[{text:'unverified'}]}}});
 }
});
test('polling and history distinguish abstention, clarification and generation failures',async()=>{
 const page=answeredPage();
 const question=page.items.find(item=>item.role==='user');
 const request=newSend(question.text??'بودجه چیست؟',page.conversation_id);
 const poll=()=>recoverLiveResult(request,'attempt_1','trace_attempt_1');
 const envelope={kind:'arvan_staging_live_result',contract_version:'staging.arvan_live_result.v1',
  attempt_id:'attempt_1',attempt_trace_id:'trace_attempt_1'};
 const results=[
  {state:'READY',outcome:'NO_ANSWER',claims:[]},
  {state:'READY',outcome:'CLARIFICATION',claims:[],reply:'لطفاً موضوع را روشن‌تر کنید.'},
  {state:'REVIEW_REQUIRED',outcome:null,claims:[],failure:'NO_USABLE_RESPONSE'},
  {state:'UNKNOWN',outcome:null,claims:[],failure:'TIMEOUT'},
  {state:'UNKNOWN',outcome:null,claims:[],failure:'PROVIDER_UNAVAILABLE'},
 ];
 for(const result of results){
  await withFetch(async(url)=>reply(String(url).includes('/live-result?')?{...envelope,...result}:
   {...page,staging_live_answers:{[question.message_id]:result}}),async()=>{
   assert.deepEqual(await poll(),result);
   assert.deepEqual((await messages(page.conversation_id,2)).liveAnswers[question.message_id],result);
  });
 }
 assert.equal(liveTechnicalFailureLabel('NO_USABLE_RESPONSE'),'پاسخ قابل‌استفاده برنگشت');
 assert.notEqual(liveTechnicalFailureLabel('TIMEOUT'),liveTechnicalFailureLabel('PROVIDER_UNAVAILABLE'));
 await reject(poll,{...envelope,state:'READY',outcome:'NO_ANSWER',claims:[],failure:'NO_USABLE_RESPONSE'});
 await withFetch(async()=>reply({error:'SIGNED_PRODUCT_API_UNAVAILABLE'},503),async()=>{
  await assert.rejects(poll,e=>e instanceof HistoryFailure&&e.status===503&&e.reason==='unavailable');
 });
});
test('wire IDs original null, contract version and replay scope',()=>{
 const first=newSend('پرسش اول',null),second=newSend('پرسش دوم','conv_1');
 assert.ok(conformsToProductV1(first,'send_message_request'));
 assert.ok(conformsToProductV1(second,'send_message_request'));
 assert.equal(first.requested_conversation_id,null);
 assert.equal(second.requested_conversation_id,'conv_1');
 assert.notEqual(first.client_message_id,second.client_message_id);
 assert.notEqual(first.idempotency_key,second.idempotency_key);
 assert.ok(conformsToProductV1(newCreate('عنوان'),'create_conversation_request'));
});
test('cursor merge retains first occurrence',()=>{
 assert.deepEqual(mergeUnique([{id:'a',text:1}],[{id:'a',text:2},{id:'b'}],x=>x.id),
   [{id:'a',text:1},{id:'b'}]);
});
test('send receipt complete required fields, owner, scope and replay',async t=>{
 const request=newSend('متن',null),good=receipt(request);
 await withFetch(async(url,opts)=>{
   assert.equal(url,'/api/history/messages');assert.deepEqual(JSON.parse(opts.body),request);
   return reply(good);
 },async()=>assert.deepEqual(await sendMessage(request),{id:'conv_1',messageId:'msg_1'}));
 await withFetch(async()=>reply({...good,disposition:'replayed'}),
   async()=>assert.deepEqual(await sendMessage(request),{id:'conv_1',messageId:'msg_1'}));
 await withFetch(async()=>reply({kind:'error_response',contract_version:'product.v1'},409),
   async()=>assert.rejects(sendMessage(request),e=>e.reason==='conflict'));
 const badCases=[
  ['missing request_id',v=>{delete v.request_id}],
  ['missing owner',v=>{delete v.owner_user_id}],
  ['malformed hash',v=>{v.payload_sha256='bad'}],
  ['wrong idempotency scope',v=>{v.idempotency_scope='wrong'}],
  ['mismatched client ID',v=>{v.client_message_id='other'}],
  ['invalid resolved ID',v=>{v.resolved_conversation_id=''}]
 ];
 for(const [name,change] of badCases)await t.test(name,()=>reject(()=>sendMessage(request),mutate(good,change)));
 const existing=newSend('متن','conv_1');
 await reject(()=>sendMessage(existing),mutate(receipt(existing),v=>{v.resolved_conversation_id='conv_other'}));
});
test('create receipt must have a matching owner, active conversation and metadata',async()=>{
 const request=newCreate('نمونه'),good=valid('valid_history_create_receipt');
 good.client_conversation_id=request.client_conversation_id;
 good.idempotency_key=request.idempotency_key;
 await withFetch(async()=>reply(good),async()=>assert.equal(await createConversation(request),'conv_1'));
 await reject(()=>createConversation(request),mutate(good,v=>{delete v.trace_id}));
 await reject(()=>createConversation(request),mutate(good,v=>{v.conversation.owner_user_id='other'}));
 await reject(()=>createConversation(request),mutate(good,v=>{v.conversation.state='deletion_requested'}));
});
test('status accepts valid stages; current poll trace does not replace T2 attempt trace',async()=>{
 const req=newSend('پرسش',null),committed=status(req,'answer_committed');
 assert.notEqual(committed.request_id,committed.attempt_request_id);
 assert.notEqual(committed.trace_id,committed.attempt_trace_id);
 for(const phase of ['not_found','persisted','attempt_pending','attempt_unknown','failed','cancelled','answer_committed']){
  let query;
  await withFetch(async(url,opts)=>{
    assert.equal(opts.method,'GET');query=new URL(url,'http://testserver');
    return reply(status(req,phase));
  },async()=>{
    const result=await recoverStatus(req);
    assert.equal(result.status,phase);
    assert.equal(result.answer===null,phase!=='answer_committed');
    if(result.answer)assert.equal(result.answer.message_id,'msg_2');
  });
  assert.equal(query.searchParams.get('requested_conversation_id'),'');
 }
});
test('unknown state and inconsistent T1/T2/T3 never confirm persistence',async t=>{
 const req=newSend('پرسش',null),persisted=status(req,'persisted');
 const committed=status(req,'answer_committed');
 const invalidCases=[
  ['unknown status enum',mutate(persisted,v=>{v.status='totally_confirmed'})],
  ['persisted with Attempt',mutate(persisted,v=>{v.attempt_id='attempt_1'})],
  ['persisted with Answer',mutate(persisted,v=>{v.answer=structuredClone(committed.answer)})],
  ['pending with final Answer',mutate(committed,v=>{v.status='attempt_pending'})],
  ['unknown with final Answer',mutate(committed,v=>{v.status='attempt_unknown'})],
  ['failed with final Answer',mutate(committed,v=>{v.status='failed'})],
  ['cancelled with final Answer',mutate(committed,v=>{v.status='cancelled'})],
  ['committed without Answer',mutate(committed,v=>{v.answer=null})],
  ['committed without Attempt ID',mutate(committed,v=>{v.attempt_id=null})],
  ['wrong final Answer ID',mutate(committed,v=>{v.answer_id='ans_wrong'})],
  ['wrong reserved Answer ID',mutate(committed,v=>{v.reserved_answer_id='ans_wrong'})],
  ['wrong Answer conversation',mutate(committed,v=>{v.answer.conversation_id='conv_other'})],
  ['Answer points at user Message',mutate(committed,v=>{v.answer.message_id='msg_1'})],
  ['Answer request uses current poll rather than Attempt',mutate(committed,v=>{v.answer.request_id=v.request_id})],
  ['Answer trace uses current poll rather than Attempt',mutate(committed,v=>{v.answer.trace_id=v.trace_id})],
  ['Answer trace mismatches Attempt',mutate(committed,v=>{v.answer.trace_id='trace_unrelated'})],
  ['status scope mismatch',mutate(persisted,v=>{v.idempotency_key='key_other1234'})],
  ['missing current trace',mutate(persisted,v=>{delete v.trace_id})],
 ];
 for(const [name,bad] of invalidCases)
  await t.test(name,()=>reject(()=>recoverStatus(req),bad));
});
test('conversation list: owner, required fields, cursor and limit',async t=>{
 const good=valid('valid_paginated_conversations');good.page.limit=2;
 await withFetch(async()=>reply(good),async()=>{
  const result=await conversations(2);assert.equal(result.items[0].id,'conv_1');
 });
 const badCases=[
  ['missing scope owner',v=>{delete v.scope_user_id}],
  ['cross-owner item',v=>{v.items[0].owner_user_id='other'}],
  ['invalid conversation state',v=>{v.items[0].state='invalid'}],
  ['missing created_at',v=>{delete v.items[0].created_at}],
  ['duplicate conversation',v=>{v.items.push(structuredClone(v.items[0]))}],
  ['has_more without cursor',v=>{v.page.has_more=true}],
  ['extra cursor without has_more',v=>{v.page.next_cursor='cursor'}],
  ['limit different than requested',v=>{v.page.limit=20}]
 ];
 for(const [name,change] of badCases)
  await t.test(name,()=>reject(()=>conversations(2),mutate(good,change)));
});
test('message page requires exactly one related Answer for each assistant Message',async t=>{
 const good=answeredPage();
 await withFetch(async()=>reply(good),async()=>{
  const result=await messages('conv_1');
  assert.deepEqual(result.items.map(x=>x.id),['msg_1','msg_2']);
  assert.deepEqual(result.answers.map(x=>x.id),['ans_1']);
 });
 const badCases=[
  ['assistant Answer missing',v=>{v.answers=[]}],
  ['duplicate Answer',v=>{v.answers.push(structuredClone(v.answers[0]))}],
  ['duplicate Message',v=>{v.items.push(structuredClone(v.items[1]))}],
  ['unrelated assistant Message',v=>{v.answers[0].message_id='msg_wrong'}],
  ['Answer ID mismatch',v=>{v.answers[0].answer_id='ans_wrong'}],
  ['Answer wrong conversation',v=>{v.answers[0].conversation_id='conv_wrong'}],
  ['cross-owner Message',v=>{v.items[0].owner_user_id='other'}],
  ['user message with Answer',v=>{v.items[0].answer_id='ans_1'}],
  ['assistant without Answer ID',v=>{v.items[1].answer_id=null}],
  ['duplicate Claim ID',v=>{v.answers[0].claims.push({...v.answers[0].claims[0]})}],
  ['asymmetric citation',v=>{v.answers[0].citations[0].claim_ids=['other_claim']}],
  ['missing text',v=>{delete v.items[0].text}],
  ['page over requested limit',v=>{v.page.limit=1}],
  ['cursor without has_more',v=>{v.page.next_cursor='cursor'}]
 ];
 for(const [name,change] of badCases)
  await t.test(name,()=>reject(()=>messages('conv_1'),mutate(good,change)));
});
test('401 unauthorized and network unknown never become Mock success',async()=>{
 await withFetch(async()=>reply({kind:'error_response',contract_version:'product.v1'},401),
   async()=>assert.rejects(conversations(),e=>e instanceof HistoryFailure&&e.reason==='unauthorized'));
 await withFetch(async()=>{throw new Error('transport result unknown');},
   async()=>assert.rejects(sendMessage(newSend('متن','conv_1')),
    e=>e instanceof HistoryFailure&&e.reason==='unknown'));
 assert.match(failureLabel(new HistoryFailure(401,'unauthorized')),/ورود/);
});

test('429 uses the trusted quota body and localized exhaustion message',async()=>{
 const body={code:'DAILY_QUOTA_EXCEEDED',daily_quota:{limit:100,remaining:0}};
 await withFetch(async()=>reply(body,429),async()=>{
  await assert.rejects(()=>sendMessage(newSend('پرسش',null)),e=>{
   assert.equal(e.status,429);
   assert.deepEqual(e.dailyQuota,body.daily_quota);
   assert.equal(failureLabel(e),'سقف مجاز پرسش روزانه شما (۱۰۰ پرسش) تکمیل شده است؛ فردا دوباره تلاش کنید.');
   return true;
  });
 });
});

test('busy errors have a specific localized retry message',()=>{
 assert.equal(failureLabel(new HistoryFailure(503,'busy')),
  'سامانه در حال حاضر شلوغ است؛ لطفاً چند دقیقهٔ دیگر دوباره تلاش کنید.');
 assert.match(failureLabel(new HistoryFailure(503,'busy',undefined,125)),/حدود ۳ دقیقه/);
});

test('ENGINE_BUSY keeps the transport hint and gives a minute-scale message',async()=>{
 const body={kind:'error_response',contract_version:'product.v1',
   request_id:'a'.repeat(32),trace_id:'b'.repeat(32),
   error:{category:'technical',code:'ENGINE_BUSY',message:'History unavailable.'}};
 await withFetch(async()=>new Response(JSON.stringify(body),{
   status:503,headers:{'Content-Type':'application/json','Retry-After':'5'},
 }),async()=>{
  await assert.rejects(()=>sendMessage(newSend('پرسش',null)),e=>{
   assert.equal(e.reason,'busy');
   assert.equal(e.retryAfterSeconds,5);
   assert.match(failureLabel(e),/چند دقیقهٔ دیگر/);
   assert.doesNotMatch(failureLabel(e),/ثانیه/);
   return true;
  });
 });
});

test('sidebar requests twenty conversations by default',async()=>{
  const result=valid('valid_paginated_conversations');
  result.page.limit=20;
  await withFetch(async url=>{
    assert.equal(url,'/api/history/conversations?limit=20');
    return reply(result);
  },()=>conversations());
});

test('Stop aborts the same Send and status requests without another POST',async()=>{
  const send=newSend('پرسش مالی',null);
  const controller=new AbortController();
  const requests=[];
  await withFetch((url,options)=>{
    requests.push([url,options.method]);
    return new Promise((resolve,reject)=>{
      options.signal.addEventListener('abort',()=>reject(options.signal.reason),{once:true});
    });
  },async()=>{
    const post=sendMessage(send,controller.signal);
    const status=recoverStatus(send,controller.signal);
    controller.abort();
    await assert.rejects(post,HistoryFailure);
    await assert.rejects(status,HistoryFailure);
  });
  assert.equal(requests.filter(([,method])=>method==='POST').length,1);
});

test('chat transport errors keep distinct codes and Persian messages', () => {
 const cases = [
   ['timeout', 'TIMEOUT'],
   ['invalid', 'UNUSABLE_RESPONSE'],
   ['busy', 'TEMPORARY_UNAVAILABLE'],
   ['offline', 'NETWORK_OFFLINE'],
   ['unauthorized', 'QUOTA_OR_SESSION_EXPIRED'],
 ];
 const labels = new Set();
 for (const [reason, code] of cases) {
   const failure = new HistoryFailure(0, reason);
   assert.equal(historyErrorCode(failure), code);
   labels.add(failureLabel(failure));
 }
 assert.equal(labels.size, cases.length);
});

test('folder creation sends the folder and CSRF in one request',async()=>{
 const folder='1'.repeat(32);
 const request=newCreate(null);
 const good=valid('valid_history_create_receipt');
 Object.assign(good,{client_conversation_id:request.client_conversation_id,idempotency_key:request.idempotency_key});
 good.conversation.title=null;
 await withFetch(async(path,options)=>{
  assert.equal(path,'/api/history/conversations?folder='+folder);
  assert.equal(options.method,'POST');
  assert.equal(options.headers['X-CSRF-Token'],'fixture-csrf');
  assert.deepEqual(JSON.parse(options.body),request);
  return reply(good,201);
 },async()=>assert.equal(await createConversation(request,{id:folder,csrf:'fixture-csrf'}),good.conversation.conversation_id));
});

test('owner-validated detail carries the active folder and title outside the base contract',async()=>{
 const page=answeredPage();
 const folder='1'.repeat(32);
 const detail={...page,conversation_sidebar:{title:'۱۳',folder_id:folder,pinned_at:null}};
 await withFetch(async()=>reply(detail),async()=>{
  assert.deepEqual((await messages(page.conversation_id,2)).sidebar,{title:'۱۳',folderId:folder,pinnedAt:null});
 });
 await reject(()=>messages(page.conversation_id,2),{...detail,conversation_sidebar:{...detail.conversation_sidebar,folder_id:'invalid'}});
});

test('private chat timeout, unusable and service failures keep their wire codes',async()=>{
 const question=newSend('پرسش مالی چیست؟',null);
 for(const [status,code] of [[504,'TIMEOUT'],[502,'UNUSABLE_RESPONSE'],[503,'TEMPORARY_UNAVAILABLE']]){
  await withFetch(async()=>new Response('{}',{status,headers:{'X-Chat-Error-Code':code}}),
   async()=>assert.rejects(()=>sendMessage(question),error=>historyErrorCode(error)===code));
 }
});

test('browser fetch network rejection is distinct from an HTTP service outage',async()=>{
 const question=newSend('پرسش مالی چیست؟',null);
 await withFetch(async()=>{throw new TypeError('network error');},
  async()=>assert.rejects(()=>sendMessage(question),error=>historyErrorCode(error)==='NETWORK_OFFLINE'));
});


test('coach and history share distinct HTTP errors without treating unusable replies as owner mismatch',async()=>{
 const expected=[
  [504,'TEMPORARY_UNAVAILABLE','timeout',/زمان پاسخ‌دهی/],
  [502,'UNUSABLE_RESPONSE','unusable',/پاسخ قابل‌استفاده/],
  [503,'TEMPORARY_UNAVAILABLE','unavailable',/موقتاً/],
  [401,'QUOTA_OR_SESSION_EXPIRED','unauthorized',/ورود/],
 ];
 for(const path of ['/api/coach/turns','/api/history/messages']){
  for(const [status,code,reason,label] of expected){
   await withFetch(async()=>new Response('{}',{status,headers:{'X-Chat-Error-Code':code}}),
    ()=>assert.rejects(()=>requestChatJson(path,{method:'POST'},1000),error=>{
     assert.equal(error.reason,reason);
     assert.match(failureLabel(error),label);
     return true;
    }));
  }
  await withFetch(async()=>reply({code:'DAILY_QUOTA_EXCEEDED',daily_quota:{limit:10,remaining:0}},429),
   ()=>assert.rejects(()=>requestChatJson(path,{method:'POST'},1000),error=>{
    assert.equal(error.reason,'quota');
    assert.match(failureLabel(error),/۱۰ پرسش/);
    return true;
   }));
  await withFetch(async()=>{throw new TypeError('network lost');},
   ()=>assert.rejects(()=>requestChatJson(path,{method:'POST'},1000),error=>{
    assert.equal(historyErrorCode(error),'NETWORK_OFFLINE');
    assert.equal(failureLabel(error),CHAT_CONNECTION_MESSAGE);
    return true;
   }));
 }
 await withFetch(async()=>reply(null),async()=>{
  assert.equal(await requestChatJson('/api/coach/turns',{method:'POST'},1000),null);
 });
});

test('a disconnected response body is a transport failure, not an invalid owner document',async()=>{
 const response=new Response(new ReadableStream({
  start(controller){controller.error(new TypeError('connection lost while reading'));}
 }));
 await withFetch(async()=>response,()=>assert.rejects(
  ()=>requestChatJson('/api/history/conversations',{method:'GET'},1000),
  error=>error.reason==='offline'&&historyErrorCode(error)==='NETWORK_OFFLINE'));
});

test('a client-side deadline does not become an offline result',async()=>{
 await withFetch(async(_url,{signal})=>{
  await new Promise(resolve=>setTimeout(resolve,20));
  assert.equal(signal.aborted,true);
  throw signal.reason;
 },()=>assert.rejects(()=>requestChatJson('/api/coach/turns',{method:'POST'},1),
  error=>error.status===0&&error.reason==='timeout'&&historyErrorCode(error)==='TIMEOUT'));
});
