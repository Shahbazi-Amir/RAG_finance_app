/** Run against a loopback Next build. All history requests use synthetic fixtures. */
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdtemp,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {blockedCapability,selectRuntimeCapability} from '../../../apps/web/src/ui/runtime-capability.ts';

const origin=new URL(process.env.CHAT_CONNECTION_TEST_ORIGIN??'http://127.0.0.1:31846');
assert.equal(origin.protocol,'http:');
assert.equal(origin.hostname,'127.0.0.1');
const fixtures=JSON.parse(await readFile(
  new URL('../../../packages/contracts/fixtures/product.v1.cases.json',import.meta.url),'utf8')).cases;
const fixture=id=>structuredClone(fixtures.find(item=>item.case_id===id).document);
const conversations=fixture('valid_paginated_conversations');
conversations.items=conversations.items.filter(item=>item.conversation_id==='conv_1');
conversations.page={limit:20,has_more:false,next_cursor:null};
assert.equal(conversations.items.length,1);
const messages=fixture('valid_history_messages_page');
messages.page.limit=30;
for(const id of ['msg_2','msg_3'])messages.items.push({...messages.items[0],message_id:id,text:'نمونه '+id});
const labels=['متن پاسخ اول برای آزمون اتصال','متن پاسخ دوم برای آزمون اتصال','پاسخ تازه پس از اتصال'];
const answer=text=>({state:'READY',outcome:'ANSWER',claims:[{text,quote:'نقل‌قول نمونه',chunk_id:'fixture'}]});
const checkpoint={requested_conversation_id:'conv_1',resolved_conversation_id:'conv_1',
  client_message_id:'client_msg_1',idempotency_key:'key_request_12345',created_at:Date.now()};
const status={...fixture('valid_history_status_not_found'),requested_conversation_id:'conv_1',
  resolved_conversation_id:'conv_1',message_id:'msg_3',status:'attempt_pending',attempt_id:'attempt_1',
  attempt_request_id:'req_attempt_1',attempt_trace_id:'trace_attempt_1',reserved_answer_id:'ans_1'};
const liveEnvelope={kind:'arvan_staging_live_result',contract_version:'staging.arvan_live_result.v1',
  attempt_id:status.attempt_id,attempt_trace_id:status.attempt_trace_id};
const capability=selectRuntimeCapability({appOnly:false,approvedLive:true,approvedNoDispatch:false,ciFixture:false});

const profile=await mkdtemp(join(tmpdir(),'rag-chat-connection-'));
const chrome=spawn(process.env.CHAT_CONNECTION_CHROME??'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ['--headless','--disable-background-networking','--disable-component-update','--no-first-run',
    '--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
let ws;
let network='healthy';
let completed=false;
let disabled=false;
let capabilitiesFailed=0;
let statusFailed=0;
const errors=[];
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(label,check){
  for(let tries=0;tries<100;tries++){
    if(await check())return;
    await wait(100);
  }
  assert.fail(label);
}
try{
  let endpoint;
  await until('Chrome did not initialize',async()=>{
    const port=(await readFile(join(profile,'DevToolsActivePort'),'utf8').catch(()=>'')).split('\n')[0];
    if(!port)return false;
    const pages=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json();
    endpoint=pages.find(page=>page.type==='page')?.webSocketDebuggerUrl;
    return endpoint;
  });
  ws=new WebSocket(endpoint);
  await once(ws,'open');
  let id=0;
  const pending=new Map();
  const call=(method,params={})=>new Promise((resolve,reject)=>{
    pending.set(++id,{resolve,reject});
    ws.send(JSON.stringify({id,method,params}));
  });
  const fulfill=(requestId,value,responseCode=200)=>call('Fetch.fulfillRequest',{
    requestId,responseCode,responseHeaders:[{name:'Content-Type',value:'application/json'}],
    body:Buffer.from(JSON.stringify(value)).toString('base64')
  });
  async function serve({requestId,request}){
    const path=new URL(request.url).pathname;
    if(network!=='healthy'){
      if(path.endsWith('/product-capabilities'))capabilitiesFailed++;
      if(path.endsWith('/status'))statusFailed++;
      return network==='disconnected'?call('Fetch.failRequest',{requestId,errorReason:'InternetDisconnected'}):
        fulfill(requestId,{},504);
    }
    if(path.endsWith('/product-capabilities'))return fulfill(requestId,disabled?blockedCapability():capability);
    if(path==='/api/history/conversations')return fulfill(requestId,conversations);
    if(path.endsWith('/conversations/conv_1/messages'))return fulfill(requestId,{...messages,
      staging_live_answers:{msg_1:answer(labels[0]),msg_2:answer(labels[1]),...(completed?{msg_3:answer(labels[2])}:{})}});
    if(path.endsWith('/status'))return fulfill(requestId,status);
    if(path.endsWith('/live-result'))return fulfill(requestId,{...liveEnvelope,
      ...(completed?answer(labels[2]):{state:'PENDING',outcome:null,claims:[]})});
    if(path.endsWith('/daily-quota'))return fulfill(requestId,{limit:null,remaining:null});
    if(disabled&&/\/(?:engine-status|retrieved-sources)$/.test(path))return fulfill(requestId,{},404);
    throw new Error('Unexpected request: '+path);
  }
  ws.addEventListener('message',({data})=>{
    const event=JSON.parse(data);
    if(event.method==='Fetch.requestPaused')void serve(event.params).catch(error=>errors.push(String(error)));
    if(event.method==='Runtime.exceptionThrown')errors.push(event.params.exceptionDetails.text);
    if(event.method==='Runtime.consoleAPICalled'&&event.params.type==='error')errors.push('console.error');
    const request=pending.get(event.id);
    if(request){pending.delete(event.id);event.error?request.reject(event.error):request.resolve(event.result);}
  });
  const read=async expression=>{
    const value=await call('Runtime.evaluate',{expression,returnByValue:true});
    assert.equal(value.exceptionDetails,undefined);
    return value.result.value;
  };
  await call('Runtime.enable');
  await call('Page.enable');
  await call('Fetch.enable',{patterns:[
    {urlPattern:origin.origin+'/api/history/*'},{urlPattern:origin.origin+'/api/product-capabilities'}
  ]});
  await call('Page.addScriptToEvaluateOnNewDocument',{source:
    `sessionStorage.setItem('rag-finance-attempt-correlation-v1',${JSON.stringify(JSON.stringify([checkpoint]))})`});
  await call('Page.navigate',{url:origin.origin+'/history?chat=conv_1'});
  const pane=()=>read("document.querySelector('[role=log]')?.innerText??''");
  await until('Initial history and live responses were not rendered',async()=>{
    const text=await pane();
    return labels.slice(0,2).every(label=>text.includes(label))&&
      await read("document.querySelector('[data-testid=history-stop]')!==null");
  });
  const ordered=()=>read(`Array.from(document.querySelectorAll('[data-testid^="history-message-"]'),row=>row.dataset.testid)`);
  const before=await ordered();
  assert.equal(before.length,3);
  for(const kind of ['disconnected','timeout']){
    const oldCapabilityCount=capabilitiesFailed,oldStatusCount=statusFailed;
    network=kind;
    await read("window.dispatchEvent(new Event('focus'))");
    await until('Both reads must actually fail',()=>capabilitiesFailed>oldCapabilityCount&&statusFailed>oldStatusCount);
    await until('Connection warning missing',()=>read("document.querySelector('[data-testid=chat-connection-warning]')!==null"));
    for(const [width,height] of [[1440,900],[768,1024],[390,844]]){
      await call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
      const text=await pane();
      assert.ok(text.includes(labels[0])&&text.indexOf(labels[1])>text.indexOf(labels[0]));
      assert.deepEqual(await ordered(),before);
      assert.doesNotMatch(text,/وضعیت از API دریافت شده است|پردازش با خطای فنی پایان یافته است/);
      assert.equal(await read("document.querySelectorAll('[data-testid=chat-connection-warning]').length"),1);
      assert.equal(await read("document.querySelector('[data-testid=educational-boundary]')"),null);
      assert.equal(await read("document.querySelector('[data-testid=history-question]').disabled"),false);
      assert.ok(await read('document.documentElement.scrollWidth<=innerWidth'));
    }
    network='healthy';
    completed=kind==='timeout';
    await read("window.dispatchEvent(new Event('online'))");
    await until('Connection warning persisted after recovery',()=>read("!document.querySelector('[data-testid=chat-connection-warning]')"));
  }
  await until('Recovered status did not deliver the answer',async()=>(await pane()).includes(labels[2]));
  assert.deepEqual(await ordered(),before);
  disabled=true;
  await read("window.dispatchEvent(new Event('focus'))");
  await until('Valid disabled capability must show its notice',()=>read(
    "Boolean(document.querySelector('[data-testid=educational-boundary]'))"));
  assert.equal(await read("document.querySelector('[data-testid=history-question]').disabled"),true);
  assert.deepEqual(errors,[]);
  console.log('History kept its answers and order across disconnect and timeout at all three viewport sizes. Recovery and explicit capability disable passed.');
}finally{
  ws?.close();
  if(chrome.exitCode===null){chrome.kill();await once(chrome,'exit');}
  await rm(profile,{recursive:true,force:true,maxRetries:3});
}
