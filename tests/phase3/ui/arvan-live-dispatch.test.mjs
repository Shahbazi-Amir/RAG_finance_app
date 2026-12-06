import assert from 'node:assert/strict';
import test from 'node:test';
import {
  decodeRuntimeCapability,selectRuntimeCapability
} from '../../../apps/web/src/ui/runtime-capability.ts';
import {conversations,HistoryFailure,recoverLiveResult,retryHistoryRead} from '../../../apps/web/src/history/client.ts';

test('history read retries temporary failures twice and stops on a definitive denial',async()=>{
  const pauses=[];
  let calls=0;
  const value=await retryHistoryRead(async()=>{
    if(++calls<3)throw new HistoryFailure(503,'unavailable');
    return 'same-owner';
  },()=>true,async ms=>{pauses.push(ms);});
  assert.equal(value,'same-owner');
  assert.deepEqual(pauses,[500,1500]);
  const denied=new HistoryFailure(401,'unauthorized');
  await assert.rejects(retryHistoryRead(async()=>{throw denied;},()=>true,
    async()=>assert.fail('401 is not retryable')),error=>error===denied);
});

test('aborted response body is temporary while malformed JSON is invalid',async t=>{
  const fetch=t.mock.method(globalThis,'fetch',async()=>({
    ok:true,json:async()=>{throw new DOMException('interrupted','AbortError');}
  }));
  await assert.rejects(conversations(2,null),error=>error instanceof HistoryFailure&&error.reason==='unknown');
  fetch.mock.mockImplementation(async()=>new Response('{'));
  await assert.rejects(conversations(2,null),error=>error instanceof HistoryFailure&&error.reason==='invalid');
});

test('the v2 live capability is opt-in and remains blocked by app-only policy',()=>{
  const input={appOnly:false,approvedNoDispatch:false,ciFixture:false,approvedLive:true};
  const enabled=selectRuntimeCapability(input);
  assert.equal(enabled.send_mode,'LIVE_DISPATCH');
  assert.deepEqual(decodeRuntimeCapability(enabled),enabled);
  assert.equal(decodeRuntimeCapability({...enabled,contract_version:'ui.runtime_capabilities.v1'}),null);
  assert.equal(decodeRuntimeCapability({...enabled,generation_available:false}),null);
  assert.equal(selectRuntimeCapability({...input,appOnly:true}).send_mode,'DISABLED');
});

test('live result is a GET and checks the persisted attempt and trace',async t=>{
  const attempt='a'.repeat(32),trace='b'.repeat(32);
  const record={requested_conversation_id:null,client_message_id:'client',idempotency_key:'key12345'};
  const claims=[{text:'پاسخ',quote:'نقل‌قول',chunk_id:'chunk'}];
  t.mock.method(globalThis,'fetch',async (url,opts)=>{
    assert.match(url,/\/message-requests\/live-result\?requested_conversation_id=&client_message_id=client&idempotency_key=key12345$/);
    assert.equal(opts.method,'GET');
    return Response.json({kind:'arvan_staging_live_result',contract_version:'staging.arvan_live_result.v1',
      attempt_id:attempt,
      attempt_trace_id:trace,state:'READY',outcome:'ANSWER',claims});
  });
  assert.deepEqual(await recoverLiveResult(record,attempt,trace),{state:'READY',outcome:'ANSWER',claims});
  await assert.rejects(recoverLiveResult(record,attempt,'c'.repeat(32)),/invalid/);
});

test('new live answers retain formatted prose and each citation independently',async t=>{
  const attempt='a'.repeat(32),trace='b'.repeat(32);
  const record={requested_conversation_id:null,client_message_id:'client',idempotency_key:'key12345'};
  const claims=Array.from({length:10},(_,i)=>({text:'توضیح',quote:'نقل‌قول',chunk_id:`chunk-${i}`}));
  const answer_markdown='شروع\n\n- **عنوان** — توضیح\n\nجمع‌بندی';
  const envelope={kind:'arvan_staging_live_result',contract_version:'staging.arvan_live_result.v1',
    attempt_id:attempt,attempt_trace_id:trace,state:'READY',outcome:'ANSWER',claims,answer_markdown};
  const fetch=t.mock.method(globalThis,'fetch',async()=>Response.json(envelope));
  assert.deepEqual(await recoverLiveResult(record,attempt,trace),
    {state:'READY',outcome:'ANSWER',claims,answer_markdown});
  fetch.mock.mockImplementation(async()=>Response.json({...envelope,answer_markdown:{text:'invalid'}}));
  await assert.rejects(recoverLiveResult(record,attempt,trace),/invalid/);
});

test('the live result accepts conversational text without grounded claims',async t=>{
  const attempt='a'.repeat(32),trace='b'.repeat(32);
  const record={requested_conversation_id:null,client_message_id:'client',idempotency_key:'key12345'};
  const reply='سلام! من مشاور مالی‌ات هستم.';
  const body={kind:'arvan_staging_live_result',contract_version:'staging.arvan_live_result.v1',
    attempt_id:attempt,attempt_trace_id:trace,state:'READY',outcome:'CONVERSATIONAL',claims:[],reply};
  const fetch=t.mock.method(globalThis,'fetch',async ()=>Response.json(body));
  assert.deepEqual(await recoverLiveResult(record,attempt,trace),
    {state:'READY',outcome:'CONVERSATIONAL',claims:[],reply});
  fetch.mock.mockImplementation(async ()=>Response.json({...body,reply:''}));
  await assert.rejects(recoverLiveResult(record,attempt,trace));
});

test('live technical failure is distinct from an evidence gap and accepts only public codes',async t=>{
  const attempt='a'.repeat(32),trace='b'.repeat(32);
  const record={requested_conversation_id:null,client_message_id:'client',idempotency_key:'key12345'};
  const envelope={kind:'arvan_staging_live_result',contract_version:'staging.arvan_live_result.v1',
    attempt_id:attempt,attempt_trace_id:trace,claims:[]};
  const fetch=t.mock.method(globalThis,'fetch',async ()=>Response.json({
    ...envelope,state:'READY',outcome:'NO_ANSWER'
  }));
  assert.deepEqual(await recoverLiveResult(record,attempt,trace),
    {state:'READY',outcome:'NO_ANSWER',claims:[]});
  for(const failure of ['TIMEOUT','PROVIDER_UNAVAILABLE','TECHNICAL_ERROR']){
    fetch.mock.mockImplementation(async ()=>Response.json({...envelope,state:'UNKNOWN',outcome:null,failure}));
    assert.deepEqual(await recoverLiveResult(record,attempt,trace),
      {state:'UNKNOWN',outcome:null,claims:[],failure});
  }
  fetch.mock.mockImplementation(async ()=>Response.json({
    ...envelope,state:'UNKNOWN',outcome:null,failure:'LIVE_PROVIDER_ERROR'
  }));
  await assert.rejects(recoverLiveResult(record,attempt,trace),/invalid/);
});
