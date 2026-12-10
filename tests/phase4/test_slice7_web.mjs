import assert from 'node:assert/strict';
import test from 'node:test';
import {decodeChatUiCards,recoverLiveResult} from '../../apps/web/src/history/client.ts';

const health={kind:'financial_health',origin:'message',dti:.45};
const ladder={kind:'capability_ladder',current:'تعادل مالی',next:'تاب‌آوری مالی',focus:'صندوق اضطراری'};
const action={kind:'action_30d',title:'هزینهٔ ضروری یک ماه را ثبت کنید',category:'emergency'};

test('coach card channel validates each variant and strips malformed or private data',()=>{
  assert.deepEqual(decodeChatUiCards([health,ladder,action]),[health,ladder,action]);
  assert.deepEqual(decodeChatUiCards([{...health,owner_id:'private-user'},
    {...ladder,next:undefined},{...action,title:'unsafe\u202e'}]),[]);
  assert.deepEqual(decodeChatUiCards([health,{...health,dti:Infinity},ladder]),[health,ladder]);
  assert.deepEqual(decodeChatUiCards([{kind:'financial_health',origin:'message',dti:null}]),[]);
});

test('polling preserves the response text when the card channel is absent or invalid', async t=>{
  const original=globalThis.fetch;
  t.after(()=>{globalThis.fetch=original;});
  let cards=[health,ladder,action];
  globalThis.fetch=async()=>Response.json({
    kind:'arvan_staging_live_result',contract_version:'staging.arvan_live_result.v1',
    attempt_id:'a',attempt_trace_id:'t',state:'READY',outcome:'CONVERSATIONAL',
    claims:[],reply:'پاسخ متنی',ui_cards:cards,
  });
  const request={requested_conversation_id:null,client_message_id:'message',idempotency_key:'key'};
  const result=await recoverLiveResult(request,'a','t');
  assert.equal(result.reply,'پاسخ متنی');
  assert.deepEqual(result.ui_cards,cards);
  cards=[{kind:'action_30d',title:'متن ناقص'}];
  const fallback=await recoverLiveResult(request,'a','t');
  assert.equal(fallback.reply,'پاسخ متنی');
  assert.equal(fallback.ui_cards,undefined);
});
