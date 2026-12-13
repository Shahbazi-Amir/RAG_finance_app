/** Run against native localhost services with installed Chrome and PostgreSQL 17. */
import assert from 'node:assert/strict';
import {spawn,execFileSync} from 'node:child_process';
import {mkdtemp,readFile,rm,writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import {once} from 'node:events';

const origin='http://127.0.0.1:31840';
const distDir='.next-phase4-'+process.pid;
const webConfig='apps/web/tsconfig.json';
const nextEnv='apps/web/next-env.d.ts';
const [beforeTs,beforeEnv]=await Promise.all([readFile(webConfig,'utf8'),readFile(nextEnv,'utf8')]);
const hadAgentRules=await readFile('apps/web/AGENTS.md').then(()=>true,()=>false);
const profile=await mkdtemp('/tmp/p4-parity-chrome-');
const chromeBinary=process.env.PHASE4_TEST_CHROME??'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const pgBin=process.env.P4_LOCAL_PG_BIN??'/tmp/slice10-pg/bin';
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const sends=new Map();
const model=createServer(async (req,res)=>{
  let raw='';
  for await(const part of req)raw+=part;
  const content=JSON.parse(raw).messages[1].content;
  let question;
  try{({question}=JSON.parse(content));}
  catch{
    res.writeHead(200,{'Content-Type':'application/json'});
    res.end(JSON.stringify({choices:[{message:{content:'این سناریو فرضی است و به ثبت اطلاعات نیاز ندارد.'}}]}));
    return;
  }
  sends.set(question,(sends.get(question)??0)+1);
  if(question==='پاسخ آهسته')await wait(2500);
  const match={
    'سلام':['DIRECT_REPLY','GREETING_SMALLTALK','سلام، خوش آمدید!'],
    'ممنون':['DIRECT_REPLY','GREETING_SMALLTALK','خواهش می‌کنم!'],
    'سه صندوق من':['CALL_RAG','FINANCIAL_KB',null,'three_funds_card'],
    'درآمد ماهانهٔ من ۴۵ میلیون تومان شد':['CALL_RAG','PERSONAL_CALC_NEEDED',null,'profile_update'],
    'اگر درآمد کسی ۵۰ میلیون تومان بود چه می‌شد؟':['CALL_RAG','FINANCIAL_KB'],
    'پاسخ آهسته':['DIRECT_REPLY','GREETING_SMALLTALK','پاسخ رسید.'],
    'خطای آزمایشی':['DIRECT_REPLY','GREETING_SMALLTALK','تلاش مجدد موفق شد.'],
  }[question]??['DIRECT_REPLY','OUT_OF_SCOPE','لطفاً یک پرسش مالی بپرسید.'];
  const [action,intent,reply_text,memar_card]=match;
  const result={action,intent,reply_text,memar_card,standalone_query:action==='CALL_RAG'?question:null};
  res.writeHead(200,{'Content-Type':'application/json'});
  res.end(JSON.stringify({choices:[{message:{content:JSON.stringify(result)}}]}));
});
model.listen(0,'127.0.0.1');
await once(model,'listening');
const children=[];
let ws;
function start(command,args,options={}){
  const child=spawn(command,args,{stdio:'inherit',...options});
  children.push(child);
  return child;
}
async function until(description,fn){
  for(let i=0;i<100;i++){
    try{const item=await fn();if(item)return item;}catch{}
    await wait(200);
  }
  throw Error('Timed out: '+description);
}
try{
  start(chromeBinary,['--headless','--disable-background-networking','--disable-component-update',
    '--no-first-run','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
  start('bash',['scripts/phase4/run_local_mac_preview.sh'],{env:{...process.env,P4_LOCAL_PG_BIN:pgBin,
    P4_LOCAL_PREVIEW_STATE_DIR:profile+'/pg',P4_LOCAL_PREVIEW_WEB_PORT:'31840',
    P4_LOCAL_PREVIEW_API_PORT:'31841',P4_LOCAL_PREVIEW_PG_PORT:'31842',P4_LOCAL_PREVIEW_DIST_DIR:distDir,
    PHASE4_PREVIEW_LLM_KEY:'browser-fixture',PHASE4_PREVIEW_LLM_MODEL:'browser-fixture',
    PHASE4_PREVIEW_LLM_URL:'http://127.0.0.1:'+model.address().port}});
  const pages=await until('Chrome and Next startup',async ()=>{
    const port=(await readFile(profile+'/DevToolsActivePort','utf8')).split('\n')[0];
    const [health,debug]=await Promise.all([fetch(origin+'/phase4-preview'),fetch('http://127.0.0.1:'+port+'/json/list')]);
    if(health.ok&&debug.ok)return (await debug.json()).filter(page=>page.type==='page');
  });
  ws=new WebSocket(pages[0].webSocketDebuggerUrl);
  await once(ws,'open');
  let id=0;
  const waiting=new Map();
  ws.addEventListener('message',event=>{
    const data=JSON.parse(event.data),request=waiting.get(data.id);
    if(!request)return;
    waiting.delete(data.id);
    data.error?request.reject(Error(data.error.message)):request.resolve(data.result);
  });
  const call=(method,params={})=>new Promise((resolve,reject)=>{
    waiting.set(++id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));
  });
  const read=async expression=>{
    const result=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
    if(result.exceptionDetails)throw Error(result.exceptionDetails.exception?.description??expression);
    return result.result.value;
  };
  const query=selector=>'document.querySelector('+JSON.stringify(selector)+')';
  async function click(selector,label=''){
    await until(label||selector,()=>read(`(()=>{
      const button=[...document.querySelectorAll(${JSON.stringify(selector)})].find(element=>
        !element.disabled&&element.getClientRects().length&&element.textContent.includes(${JSON.stringify(label)}));
      if(!button)return false;
      button.click();return true;
    })()`));
  }
  async function fill(selector,text){
    await until(selector,()=>read(`(()=>{const input=${query(selector)};if(!input||input.disabled)return false;
      input.focus();input.select();return true;})()`));
    await call('Input.insertText',{text});
  }
  async function enter(modifiers=0){
    const params={key:'Enter',code:'Enter',windowsVirtualKeyCode:13,modifiers,text:'\r'};
    await call('Input.dispatchKeyEvent',{type:'keyDown',...params});
    await call('Input.dispatchKeyEvent',{type:'keyUp',...params});
  }
  async function choose(selector,value){
    await read(`(()=>{const select=${query(selector)};select.value=${JSON.stringify(value)};
      select.dispatchEvent(new Event('change',{bubbles:true}));})()`);
  }
  async function expectText(selector,text){
    await until(text,()=>read(`[...document.querySelectorAll(${JSON.stringify(selector)})]
      .some(element=>element.textContent.includes(${JSON.stringify(text)}))`));
  }
  const input='.preview-question';
  const textBox=()=>read(query(input)+'?.value');
  const reply=(text)=>expectText('.history-answer',text);
  const sidebar='.history-sidebar-scroll .nav-thread';
  const submenu='[role=menuitem]';
  const dialog='dialog[open]';
  const newChat=async ()=>{
    await click('.nav-new-chat');
    await until('fresh composer',()=>read('!document.querySelector(".message-set")&&Boolean(document.querySelector(".preview-question"))'));
  };
  const editButton=(label)=>click(dialog+' button',label);
  const messageMenu=title=>click('button[aria-label="گزینه‌های گفت‌وگوی '+title+'"]');
  const folderMenu=title=>click('button[aria-label="گزینه‌های پوشهٔ '+title+'"]');

  await call('Browser.grantPermissions',{origin,permissions:['clipboardReadWrite','clipboardSanitizedWrite']});
  await call('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
  let failedQuestion=false;
  await call('Fetch.enable',{patterns:[{urlPattern:origin+'/api/history/messages'}]});
  ws.addEventListener('message',event=>{
    const {method,params}=JSON.parse(event.data);
    if(method!=='Fetch.requestPaused')return;
    const {request,requestId}=params;
    const fail=!failedQuestion&&request.postData&&JSON.parse(request.postData).question==='خطای آزمایشی';
    if(fail){
      failedQuestion=true;
      void call('Fetch.failRequest',{requestId,errorReason:'Failed'});
    }else void call('Fetch.continueRequest',{requestId});
  });
  await call('Page.navigate',{url:origin+'/phase4-preview'});
  await fill(input,'سلام');
  const initialHeight=await read(query(input)+'.offsetHeight');
  await enter(8);
  assert.match(await textBox(),/\n/);
  await fill(input,'سطر اول\nسطر دوم\nسطر سوم\nسطر چهارم');
  assert.ok(await read(query(input)+'.offsetHeight')>initialHeight);
  await fill(input,'سلام');
  await read(query(input)+".dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',isComposing:true,bubbles:true,cancelable:true}))");
  assert.equal(await textBox(),'سلام');
  assert.equal(sends.get('سلام'),undefined);
  await enter();
  await reply('سلام، خوش آمدید!');
  assert.equal(await textBox(),'');
  assert.equal(await read(query(input)+'.offsetHeight'),initialHeight);
  assert.equal(await read('document.querySelectorAll(".history-answer [data-testid=chat-ui-cards] section").length'),0);
  await click('button[aria-label="کپی پیام"]');
  assert.equal(await read('navigator.clipboard.readText()'),'سلام');

  await newChat();
  await fill(input,'پاسخ آهسته');
  await read(`(()=>{const form=${query(input)}.form;form.requestSubmit();form.requestSubmit();})()`);
  await expectText('.message-set','در حال بررسی');
  await newChat();
  await fill(input,'ممنون');
  await enter();
  await reply('خواهش می‌کنم!');
  await click(sidebar,'پاسخ آهسته');
  await reply('پاسخ رسید.');
  assert.equal(sends.get('پاسخ آهسته'),1);

  await newChat();
  await fill(input,'خطای آزمایشی');
  assert.equal(await textBox(),'خطای آزمایشی');
  await enter();
  await expectText('.message-set','خطای آزمایشی');
  await click('.message-set button','تلاش مجدد');
  assert.ok(failedQuestion);
  await reply('تلاش مجدد موفق شد.');
  assert.equal(await read('document.querySelectorAll(".message-set").length'),1);

  await click('.conversation-folders button','پوشهٔ جدید');
  await fill(dialog+' input','پوشه آزمایش');
  await editButton('ذخیره');
  await messageMenu('سلام');
  await click(submenu,'انتقال به پوشه');
  await choose(dialog+' select','پوشه آزمایش');
  await editButton('انتقال');
  await folderMenu('پوشه آزمایش');
  await click(submenu,'تغییر نام پوشه');
  await fill(dialog+' input','پوشه بازنام‌گذاری');
  await editButton('ذخیره');
  await click('.folder-threads .nav-thread','سلام');
  await fill(input,'سه صندوق من');
  await enter();
  await reply('موجودی صندوق‌های شما');
  assert.ok(await read(`[...document.querySelectorAll('.history-answer bdi[dir=rtl]')].some(amount=>
    amount.querySelector('bdi[dir=ltr]')&&amount.textContent.endsWith(' تومان'))`));
  assert.equal(await read(`getComputedStyle(document.querySelector('.chat-card-actions button')).borderStyle`),'solid');
  await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  assert.ok(await read(`(()=>{
    const input=document.querySelector('.preview-question'), composer=input.closest('.composer');
    input.focus();
    const nav=document.querySelector('.mobile-nav').getBoundingClientRect();
    const form=input.closest('form').getBoundingClientRect();
    return getComputedStyle(input).outlineStyle==='none'&&getComputedStyle(composer).boxShadow==='none'&&
      Math.abs(nav.top-form.bottom)<=1&&document.documentElement.scrollWidth===390;
  })()`));
  await call('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
  await click('.history-answer button','ذخیرهٔ تمرین پس‌انداز');
  await expectText('.history-answer','تمرین ذخیره شد');
  assert.ok(await read('fetch("/api/history/worksheets").then(response=>response.json()).then(data=>data.items.some(item=>item.worksheet_type==="money_beliefs"))'));
  await click('.history-answer button','وضعیت مالی من');
  await expectText('#coach-panel-profile','شاخص‌های کلیدی');
  await click('.context-strip button','اقدام‌های هفته');
  await expectText('#coach-panel-actions','ساخت برنامهٔ پیشنهادی');
  await fill('.coach-add-action input','اقدام راستی‌آزمایی');
  await click('.coach-add-action button','افزودن');
  await expectText('.coach-actions','اقدام راستی‌آزمایی');
  await expectText('.context-strip','اقدام‌های هفته · ۰ از ۱');
  await click('.coach-actions input[type=checkbox]');
  await expectText('.context-strip','اقدام‌های هفته · ۱ از ۱');

  assert.equal(await read('Boolean(document.querySelector(".preview-account select"))'),false);
  for(const [role,title] of [
    ['specialist','کارتابل متخصص'],['hr','گزارش سازمانی منابع انسانی'],['admin','مدیریت سامانه'],
  ]){
    await call('Page.navigate',{url:origin+'/phase4-preview/'+role});
    await expectText('.role-workspace-heading',title);
    await until(role+' access',()=>read(`fetch('/api/history/coach-access').then(response=>response.json()).then(access=>
      ${role==='hr'?'access.organizations.length>0':'access.'+role+'===true'})`));
    assert.equal(await read('Boolean(document.querySelector(".history-sidebar"))'),false);
  }
  await call('Page.navigate',{url:origin+'/phase4-preview'});
  await reply('موجودی صندوق‌های شما');
  await call('Page.reload');
  await reply('موجودی صندوق‌های شما');
  await expectText('.folder-threads','سلام');

  await messageMenu('سلام');
  await click(submenu,'تغییر نام');
  await fill(dialog+' input','سلام و صندوق‌ها');
  await editButton('ذخیره');
  await folderMenu('پوشه بازنام‌گذاری');
  await click(submenu,'حذف پوشه');
  await editButton('حذف');
  await expectText(sidebar,'سلام و صندوق‌ها');
  await messageMenu('سلام و صندوق‌ها');
  await click(submenu,'بایگانی');
  await click('.account-trigger');
  await click(submenu,'گفت‌وگوهای بایگانی‌شده');
  await editButton('بازگردانی');
  await editButton('بستن');
  await messageMenu('سلام و صندوق‌ها');
  await click(submenu,'حذف گفت‌وگو');
  await editButton('حذف');
  assert.equal(await read('Boolean(document.querySelector(\'button[aria-label="گزینه‌های گفت‌وگوی سلام و صندوق‌ها"]\'))'),false);
  await until('conversation retained by soft delete',()=>read(`JSON.parse(sessionStorage.getItem('phase4-preview-history-v1'))
    .threads['member-1'].some(item=>item.title==='سلام و صندوق‌ها'&&item.deleted&&item.turns.length===2)`));
  await click('.rail-nav button','داشبورد مالی من');
  await expectText('#coach-panel-profile','امتیاز سلامت مالی');
  await click('.rail-nav button','آزمون‌ها و ارزیابی');
  await expectText('#coach-panel-assessment','شروع آزمون');
  // Slice 14 uses real profile and document APIs in the temporary PostgreSQL cluster.
  const snapshot=()=>read("fetch('/api/history/profile').then(response=>response.json())");
  const fieldFor=async label=>await until(label,()=>read(`(()=>{const label=[...document.querySelectorAll('dialog[open] label')]
    .find(element=>element.textContent.trim()===${JSON.stringify(label)}&&element.htmlFor);
    return label?'[id='+JSON.stringify(label.htmlFor)+']':null;})()`));
  await click('.rail-nav button','داشبورد مالی من');
  await click('.dashboard-heading button','ویرایش اعداد مالی');
  const incomeInput=await fieldFor('درآمد ماهانه (تومان)');
  await fill(incomeInput,'۹۰۷۷۶۰۰۰');
  assert.equal(await read(query(incomeInput)+'.value'),'90,776,000');
  await expectText(dialog+' .money-field small','۹۰ میلیون و ۷۷۶ هزار تومان');
  const expenseSlider=dialog+' input[aria-label="هزینهٔ ماهانه بدون اقساط (تومان)، تنظیم کشیدنی"]';
  await read(query(expenseSlider)+'.focus()');
  await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Home',code:'Home',windowsVirtualKeyCode:36});
  await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Home',code:'Home',windowsVirtualKeyCode:36});
  assert.equal(await read(query(await fieldFor('هزینهٔ ماهانه بدون اقساط (تومان)'))+'.value'),'0');
  await editButton('ذخیرهٔ جزئیات مالی');
  await expectText('.finance-toast','اعداد مالی ثبت شدند.');
  assert.equal(await read('Boolean(document.querySelector("dialog.coach-drawer[open]"))'),false);
  assert.equal((await snapshot()).amounts.monthly_income_toman,'90776000');

  const excel=profile+'/slice14.xlsx';
  execFileSync(process.env.P4_LOCAL_PYTHON??'/tmp/p4-local-python/bin/python',['-c',
    'from openpyxl import Workbook; import sys; w=Workbook(); s=w.active; s.title="بودجهٔ ماهانه"; s.append(["دسته","مبلغ واقعی"]); s.append(["درآمد ماهانه",42000000]); w.save(sys.argv[1])',excel]);
  await click('.dashboard-heading button','ورود از اکسل / سند');
  const {root}=await call('DOM.getDocument');
  const {nodeId}=await call('DOM.querySelector',{nodeId:root.nodeId,selector:'dialog[open] input[type=file]'});
  assert.ok(nodeId);
  await call('DOM.setFileInputFiles',{files:[excel],nodeId});
  await editButton('بارگذاری و پیش‌نمایش');
  const stagedIncome=await fieldFor('درآمد ماهانه');
  assert.equal(await read(query(stagedIncome)+'.value'),'42,000,000');
  assert.equal(await read(`Boolean(document.querySelector('dialog[open] input[aria-label="درآمد ماهانه، تنظیم کشیدنی"]'))`),true);
  await editButton('تأیید و ثبت نهایی');
  await expectText('.finance-toast','سند ثبت شد.');
  assert.equal(await read('Boolean(document.querySelector("dialog.coach-overlay[open]"))'),false);
  assert.equal((await snapshot()).amounts.monthly_income_toman,'42000000');

  await newChat();
  await fill(input,'اگر درآمد کسی ۵۰ میلیون تومان بود چه می‌شد؟');
  await enter();
  await reply('این سناریو فرضی است');
  assert.equal(await read(`Boolean(document.querySelector('[aria-label="پیشنهاد ثبت در پرونده"]'))`),false);
  await fill(input,'درآمد ماهانهٔ من ۴۵ میلیون تومان شد');
  await enter();
  await expectText('[aria-label="پیشنهاد ثبت در پرونده"]','۴۵٬۰۰۰٬۰۰۰ تومان');
  assert.equal((await snapshot()).amounts.monthly_income_toman,'42000000');
  await click('[aria-label="پیشنهاد ثبت در پرونده"] button','تأیید و ثبت در پروندهٔ مالی');
  await expectText('[aria-label="پیشنهاد ثبت در پرونده"]','در پروندهٔ مالی ثبت شد.');
  const saved=await snapshot();
  assert.equal(saved.amounts.monthly_income_toman,'45000000');
  await expectText('.context-strip button',saved.snapshot.computed_metrics.score.toLocaleString('fa-IR'));

  await click('.rail-nav button','آزمون‌ها و ارزیابی');
  await click('#coach-panel-assessment button','تحلیل در چت');
  await reply('سه گام عملی فوری');
  assert.equal(await read('document.querySelectorAll(".message-set").length'),1);
  assert.ok(await read('document.querySelector(".history-answer").textContent.includes("۴۵٬۰۰۰٬۰۰۰")'));
  assert.ok(await read(`(()=>{
    const tree=document.querySelector('.history-sidebar-scroll');
    const nav=document.querySelector('.rail-nav');
    const hit=nav.getBoundingClientRect();
    const rows=document.createElement('div');
    rows.style.height='3000px';
    tree.append(rows);
    const expanded=nav.getBoundingClientRect();
    const valid=tree.scrollHeight>tree.clientHeight&&expanded.bottom<innerHeight&&expanded.top-hit.top<300;
    rows.remove();
    return valid;
  })()`));
  console.log('PASS: Chrome preview composer, concurrent sends, retry, clipboard, folders, history, cards, role isolation, dashboard, assessment, Slice 14 money forms and two-way chat.');
} finally {
  ws?.close();
  for(const proc of children.reverse()){
    if(proc.exitCode===null&&proc.signalCode===null){
      const ended=once(proc,'exit');proc.kill('SIGTERM');await ended;
    }
  }
  model.closeAllConnections();
  await new Promise(resolve=>model.close(resolve));
  await rm(profile,{recursive:true,force:true});
  await rm('apps/web/'+distDir,{recursive:true,force:true});
  const afterTs=await readFile(webConfig,'utf8');
  const current=JSON.parse(afterTs);
  current.include=current.include.filter(item=>!item.startsWith(distDir+'/'));
  if(JSON.stringify(current)===JSON.stringify(JSON.parse(beforeTs)))await writeFile(webConfig,beforeTs);
  const afterEnv=await readFile(nextEnv,'utf8');
  if(afterEnv.includes(distDir))await writeFile(nextEnv,beforeEnv);
  if(!hadAgentRules)await rm('apps/web/AGENTS.md',{force:true});
}
