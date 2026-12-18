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
  client_message_id:'client_msg_1',idempotency_key:'key_request_12345',created_at:Date.now()-151_000};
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
let coachMode=false;
let coachStatus=200;
const coachKeys=[];
const heldCoach=new Map();
const cancelledCoach=new Set();
let recoverableCoachKey;
const recoveryReads=[];
const folderId="a".repeat(32);
let folderMode=false,moved=false,created=false;
let linkedMode=false;
const linkedResults={};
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
  const fulfill=(requestId,value,responseCode=200,headers=[])=>call('Fetch.fulfillRequest',{
    requestId,responseCode,responseHeaders:[{name:'Content-Type',value:'application/json'},...headers],
    body:Buffer.from(JSON.stringify(value)).toString('base64')
  });
  async function serve({requestId,request}){
    const path=new URL(request.url).pathname;
    if(coachMode&&path==='/api/coach/turns/history'){
      const query=new URL(request.url).searchParams;
      const ids=query.get('message_ids').split(',');
      return fulfill(requestId,{conversation_id:query.get('conversation_id'),owner_user_id:conversations.scope_user_id,
        results:Object.fromEntries(ids.filter(id=>linkedResults[id]).map(id=>[id,linkedResults[id]]))});
    }
    if(coachMode&&path==='/api/coach/turns/cancel'){
      const key=JSON.parse(request.postData).idempotency_key;
      cancelledCoach.add(key);
      return fulfill(requestId,{state:'CANCELLED'});
    }
    if(coachMode&&path==='/api/coach/turns/status'){
      const key=new URL(request.url).searchParams.get('idempotency_key');
      recoveryReads.push(key);
      if(cancelledCoach.has(key))return fulfill(requestId,{state:'CANCELLED'});
      return fulfill(requestId,key===recoverableCoachKey?{state:'READY',question:'تحلیل وضعیت مالی من',
        result:{reply:'پاسخ بازیابی‌شدهٔ مربی',widgets:[]}}:{state:'UNKNOWN'});
    }
    if(coachMode&&path==='/api/coach/turns'){
      const command=JSON.parse(request.postData);
      coachKeys.push(command.idempotency_key);
      if(coachStatus===-1){heldCoach.set(command.idempotency_key,requestId);return;}
      if(linkedMode&&coachStatus===200){
        assert.equal(command.conversation_id,'conv_1');
        const mid='linked_coach_'+coachKeys.length;
        const result={reply:'پاسخ ماندگار مربی',widgets:[],history:{conversation_id:'conv_1',message_id:mid}};
        linkedResults[mid]=result;
        messages.items.push({...messages.items[0],message_id:mid,text:command.question,
          created_at:'2026-03-01T00:00:00Z'});
        return fulfill(requestId,result);
      }
      if(coachStatus===0)return call('Fetch.failRequest',{requestId,errorReason:'InternetDisconnected'});
      if(coachStatus===429)return fulfill(requestId,{code:'DAILY_QUOTA_EXCEEDED',daily_quota:{limit:10,remaining:0}},429);
      return fulfill(requestId,coachStatus===200?{reply:'پاسخ آزمایشی مربی',widgets:[]}:{
        error:'FIXTURE_ERROR'
      },coachStatus,coachStatus===502?[{name:'X-Chat-Error-Code',value:'UNUSABLE_RESPONSE'}]:[]);
    }
    if(folderMode&&path==='/api/history/folders')return fulfill(requestId,{owner_user_id:conversations.scope_user_id,
      items:[{id:folderId,name:'پوشهٔ آزمایشی',active_count:Number(moved)+Number(created)}]});
    if(folderMode&&path==='/api/history/conversations'){
      const folder=new URL(request.url).searchParams.get('folder');
      if(request.method==='POST'){
        assert.equal(folder,folderId);
        const input=JSON.parse(request.postData);
        created=true;
        const receipt=fixture('valid_history_create_receipt');
        return fulfill(requestId,{...receipt,owner_user_id:conversations.scope_user_id,
          client_conversation_id:input.client_conversation_id,idempotency_key:input.idempotency_key,
          conversation:{...conversations.items[0],conversation_id:'conv_created',title:null}},201);
      }
      const items=folder===folderId?[...(created?[{...conversations.items[0],conversation_id:'conv_created',title:null,created_at:'2026-04-01T00:00:00Z'}]:[]),
        ...(moved?conversations.items:[])]:moved?[]:conversations.items;
      return fulfill(requestId,{...conversations,items});
    }
    if(folderMode&&path==='/api/history/conversations/conv_1/sidebar'){
      assert.deepEqual(JSON.parse(request.postData),{action:'move',value:folderId});
      moved=true;return fulfill(requestId,{updated:true});
    }
    if(folderMode&&path==='/api/history/conversations/conv_created/messages')
      return fulfill(requestId,{...messages,conversation_id:'conv_created',items:[],answers:[],staging_live_answers:{},
        conversation_sidebar:{title:null,folder_id:folderId,pinned_at:null}});
    if(coachMode&&['/api/history/folders','/api/history/coach-access','/api/history/profile',
      '/api/history/actions','/api/history/assessments/packs','/api/history/profile/memar-summary',
      '/api/history/learning/courses'].includes(path))return fulfill(requestId,{},503);
    if(network!=='healthy'){
      if(path.endsWith('/product-capabilities'))capabilitiesFailed++;
      if(path.endsWith('/status'))statusFailed++;
      return network==='disconnected'?call('Fetch.failRequest',{requestId,errorReason:'InternetDisconnected'}):
        fulfill(requestId,{},504);
    }
    if(path.endsWith('/product-capabilities'))return fulfill(requestId,disabled?blockedCapability():capability);
    if(path==='/api/history/conversations')return fulfill(requestId,conversations);
    if(path.endsWith('/conversations/conv_1/messages'))return fulfill(requestId,{...messages,
      staging_live_answers:{msg_1:answer(labels[0]),msg_2:answer(labels[1]),...(completed?{msg_3:answer(labels[2])}:{})},
      ...(folderMode?{conversation_sidebar:{title:conversations.items[0].title,folder_id:moved?folderId:null,pinned_at:null}}:{})});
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
    {urlPattern:origin.origin+'/api/history/*'},{urlPattern:origin.origin+'/api/product-capabilities'},
    {urlPattern:origin.origin+'/api/coach/*'}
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
  await until('Expired browser observation must stay pending',()=>read(
    "Boolean(document.querySelector('[data-testid=history-observation-expired]'))"));
  assert.equal(await read("document.querySelector('[data-error-code=TIMEOUT]')"),null);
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
  if(process.env.CHAT_COACH_FIXTURE==='1'){
    // A synthetic loopback browser proof activates the same ProductChat path
    // without real accounts or authentication infrastructure.
    coachMode=true;disabled=false;completed=true;
    await call('Network.enable');
    await call('Network.setExtraHTTPHeaders',{headers:{'x-auth-ci-proxy-proof':'p'.repeat(48)}});
    const cookie=await call('Network.setCookie',{url:origin.origin+'/',name:'__Host-rag-session',
      value:'s'.repeat(48),secure:true,path:'/'});
    assert.equal(cookie.success,true);
    await call('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
    await call('Page.navigate',{url:origin.origin+'/history?chat=conv_1'});
    await until('Coach quick actions available',()=>read(
      "[...document.querySelectorAll('button')].some(b=>b.textContent.includes('تحلیل وضعیت مالی من')&&!b.disabled)"));
    const submit=async(status,code,title='تحلیل وضعیت مالی من')=>{
      coachStatus=status;
      const count=coachKeys.length;
      await until('Coach action is available',()=>read(`[...document.querySelectorAll('button')].some(b=>b.textContent.includes(${JSON.stringify(title)})&&!b.disabled)`));
      await read(`[...document.querySelectorAll('button')].find(b=>b.textContent.includes(${JSON.stringify(title)})&&!b.disabled).click()`);
      await until('Coach POST missing',()=>coachKeys.length===count+1);
      if(code)await until('Coach error '+code,()=>read(
        "Boolean(document.querySelector('[data-error-code="+code+"]'))"));
      if(status!==401)await until('Coach no longer submitting',()=>read(
        "[...document.querySelectorAll('button')].some(b=>b.textContent.includes('تحلیل وضعیت مالی من')&&!b.disabled)"));
    };
    await submit(504,'TIMEOUT');
    coachStatus=502;
    await read("[...document.querySelectorAll('[data-testid=coach-turn-error] button')].find(b=>b.textContent.includes('تلاش مجدد')).click()");
    await until('Explicit retry returns unusable response',()=>coachKeys.length===2&&read(
      "Boolean(document.querySelector('[data-testid=coach-turn-error][data-error-code=UNUSABLE_RESPONSE]'))"));
    await until('Coach retry finished',()=>read("!document.querySelector('[data-testid=coach-pending]')"));
    await submit(503,'TEMPORARY_UNAVAILABLE');
    await submit(429,'QUOTA_OR_SESSION_EXPIRED');
    await submit(0,'NETWORK_OFFLINE');
    assert.equal(new Set(coachKeys).size,1,'an explicit retry keeps the original coach operation key');
    await read("window.dispatchEvent(new Event('online'))");
    await until('Coach reconnect clears warning',()=>read("!document.querySelector('[data-testid=chat-connection-warning]')"));
    assert.equal(coachKeys.length,5,'reconnect must not repeat a coach POST');
    const firstKey=coachKeys[0];
    await submit(200,undefined,'برنامه اقدام این هفته');
    assert.notEqual(coachKeys.at(-1),firstKey);
    await submit(200);
    await until('Coach retry reply',async()=>(await pane()).includes('پاسخ آزمایشی مربی'));
    assert.equal(coachKeys.at(-1),firstKey);
    assert.ok((await pane()).includes(labels[0]));
    // A lost response after server commit recovers from GET, including refresh.
    await submit(0,'NETWORK_OFFLINE');
    const committedKey=coachKeys.at(-1);
    const beforeRefresh=coachKeys.length;
    await read("window.__coachReloadMarker=true");
    await call('Page.reload');
    await until('New document for receipt recovery',()=>read("document.readyState==='complete'&&!window.__coachReloadMarker"));
    await call('Page.bringToFront');
    recoverableCoachKey=committedKey;
    await until('Coach shell is ready after refresh',()=>read("[...document.querySelectorAll('button')].some(b=>b.textContent.includes('تحلیل وضعیت مالی من'))"));
    await read("window.dispatchEvent(new Event('online'))");
    try{await until('Coach lost response recovered from durable receipt',async()=>(await pane()).includes('پاسخ بازیابی‌شدهٔ مربی'));}
    catch(error){console.log({committedKey,recoveryReads,correlation:await read("sessionStorage.getItem('rag-finance-coach-correlation-v1')"),text:await pane(),errors});throw error;}
    assert.equal(coachKeys.length,beforeRefresh,'refresh only reads the receipt');
    // When no result was committed, explicit retry after refresh still uses
    // the original correlation and the browser never auto-posts.
    await submit(0,'NETWORK_OFFLINE');
    const unresolvedKey=coachKeys.at(-1),unresolvedCount=coachKeys.length;
    await call('Page.navigate',{url:origin.origin+'/history?chat=conv_1'});
    await until('Uncertain receipt notice',()=>read("Boolean(document.querySelector('[data-testid=coach-recovery-pending]'))"));
    assert.equal(coachKeys.length,unresolvedCount);
    await submit(200);
    assert.equal(coachKeys.at(-1),unresolvedKey);
    // P4.1: same copy control on the recovered and normal structured turns.
    await until('Coach question and answer copy controls',()=>read(
      "Boolean([...document.querySelectorAll('.message-set')].find(row=>row.textContent.includes('پاسخ آزمایشی مربی')&&row.querySelectorAll('button[aria-label=\"کپی پیام\"]').length===2))"));
    linkedMode=true;
    await submit(200);
    await until('Linked coach result rendered exactly once',()=>read(
      "document.querySelector('[role=log]')?.innerText.split('پاسخ ماندگار مربی').length===2"));
    const linkedCount=coachKeys.length;
    await call('Page.reload');
    await until('Linked coach reply survives refresh without POST',()=>read(
      "document.querySelector('[role=log]')?.innerText.split('پاسخ ماندگار مربی').length===2"));
    assert.equal(coachKeys.length,linkedCount);
    linkedMode=false;
    folderMode=true;
    await call('Page.reload');
    const folderSelector=`[aria-controls="folder-${folderId}"]`;
    await until('Folder initially closed',()=>read(`document.querySelector(${JSON.stringify(folderSelector)})?.getAttribute('aria-expanded')==='false'`));
    await read("document.querySelector('[data-testid=conversation-conv_1]').closest('.conversation-row').querySelector('.conversation-more').click()");
    await until('Move action',()=>read("[...document.querySelectorAll('[role=menuitem]')].some(b=>b.textContent.includes('انتقال به پوشه'))"));
    await read("[...document.querySelectorAll('[role=menuitem]')].find(b=>b.textContent.includes('انتقال به پوشه')).click()");
    await until('Folder move dialog',()=>read("Boolean(document.querySelector('dialog[open] select'))"));
    await read(`(()=>{const select=document.querySelector('dialog[open] select');select.value=${JSON.stringify(folderId)};select.dispatchEvent(new Event('change',{bubbles:true}));})()`);
    await read("document.querySelector('dialog[open] button[type=submit]').click()");
    const folderActive=()=>read(`Boolean(document.querySelector('#folder-${folderId}:not([hidden]) [data-testid=conversation-conv_1][aria-current=page]'))`);
    await until('Moving active chat opened the target folder',folderActive);
    await call('Page.reload');
    try{await until('Refresh restored active chat and open folder',folderActive);}catch(error){
      console.log(await read(`({url:location.href,folders:[...document.querySelectorAll('.folder-row')].map(row=>row.innerText),active:[...document.querySelectorAll('[aria-current=page]')].map(row=>row.dataset.testid),text:document.querySelector('[role=log]')?.innerText,warning:document.querySelector('[data-testid=history-login-required]')?.innerText})`),errors);throw error;
    }
    await read("document.querySelector('button[aria-label=\"گزینه‌های پوشهٔ پوشهٔ آزمایشی\"]').click()");
    await until('Folder new chat action',()=>read("[...document.querySelectorAll('[role=menuitem]')].some(b=>b.textContent.includes('گفت‌وگوی جدید'))"));
    await read("[...document.querySelectorAll('[role=menuitem]')].find(b=>b.textContent.includes('گفت‌وگوی جدید')).click()");
    await until('New chat created directly inside folder',()=>read(`Boolean(document.querySelector('#folder-${folderId}:not([hidden]) [data-testid=conversation-conv_created][aria-current=page]'))&&new URL(location.href).searchParams.get('chat')==='conv_created'`));
    await call('Page.reload');
    await until('New folder chat survives refresh',()=>read(`Boolean(document.querySelector('#folder-${folderId}:not([hidden]) [data-testid=conversation-conv_created][aria-current=page]'))`));
    // Two actual chat views can hold independent coach operations.
    await until('Both folder conversations loaded',()=>read("Boolean(document.querySelector('[data-testid=conversation-conv_1]'))"));
    await read("document.querySelector('[data-testid=conversation-conv_1]').click()");
    await until('First chat ready',async()=>(await pane()).includes(labels[0]));
    await until('First coach action available',()=>read("[...document.querySelectorAll('button')].some(b=>b.textContent.includes('تحلیل وضعیت مالی من')&&!b.disabled)"));
    coachStatus=-1;
    const beforeConcurrent=coachKeys.length;
    await read("[...document.querySelectorAll('button')].find(b=>b.textContent.includes('تحلیل وضعیت مالی من')&&!b.disabled).click()");
    await until('First coach waiting',()=>coachKeys.length===beforeConcurrent+1&&read("Boolean(document.querySelector('[data-testid=coach-stop]'))"));
    const heldKey=coachKeys.at(-1);
    assert.match(await pane(),/در حال بررسی سؤال|جمع‌آوری منابع معتبر/);
    await read("document.querySelector('[data-testid=conversation-conv_created]').click()");
    await until('Other chat coach available',()=>read("[...document.querySelectorAll('button')].some(b=>b.textContent.includes('تحلیل وضعیت مالی من')&&!b.disabled)"));
    await submit(200);
    await until('Second chat reply despite first waiting',async()=>(await pane()).includes('پاسخ آزمایشی مربی'));
    await read("document.querySelector('[data-testid=conversation-conv_1]').click()");
    await until('Original stop visible',()=>read("Boolean(document.querySelector('[data-testid=coach-stop]'))"));
    await read("document.querySelector('[data-testid=coach-stop]').click()");
    await until('Coach cancellation acknowledged',async()=>cancelledCoach.has(heldKey)&&await read(
      "document.body.innerText.includes('ارسال توسط شما متوقف شد.')&&!document.querySelector('[data-testid=coach-stop]')"));
    await until('Composer regains focus after stopping',()=>read("document.activeElement?.id==='product-question'"));
    if(heldCoach.has(heldKey))await fulfill(heldCoach.get(heldKey),{reply:'پاسخ دیررس لغوشده',widgets:[]}).catch(()=>undefined);
    assert.ok(!(await pane()).includes('پاسخ دیررس لغوشده'));
    await call('Page.navigate',{url:origin.origin+'/history?chat=conv_1'});
    await until('History still visible before revocation',async()=>(await pane()).includes(labels[0]));
    console.log('P4.1 active chat, folder move, direct creation, refresh and coach copy controls passed.');
    console.log('P4.2 linked coach history persisted after refresh; P4.3 concurrent sends, stop, retry and focus passed.');
    await submit(401,'QUOTA_OR_SESSION_EXPIRED');
    await until('Session revocation removes old text',async()=>!(await pane()).includes(labels[0]));
    console.log('Coach timeout, unusable response, temporary outage, quota, disconnect and session revocation passed; explicit retry reused its key.');
  }
  console.log('History kept its answers and order across disconnect and timeout at all three viewport sizes. Recovery and explicit capability disable passed.');
}finally{
  ws?.close();
  if(chrome.exitCode===null){chrome.kill();await once(chrome,'exit');}
  await rm(profile,{recursive:true,force:true,maxRetries:3});
}
