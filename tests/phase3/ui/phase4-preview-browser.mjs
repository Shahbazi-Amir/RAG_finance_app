/** Run against native localhost services with installed Chrome and PostgreSQL 17. */
import assert from 'node:assert/strict';
import {spawn,execFileSync} from 'node:child_process';
import {mkdtemp,readFile,rm,writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import {once} from 'node:events';

const webPort=Number(process.env.P4_BROWSER_TEST_PORT??31840);
const origin='http://127.0.0.1:'+webPort;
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
    'درآمد ماهانه من ۴۵ میلیون تومان شد، ثبتش کن':['CALL_RAG','PERSONAL_CALC_NEEDED',null,'profile_update'],
    'اگر درآمد کسی ۴۵ میلیون تومان باشد چطور پس‌انداز کند؟':['CALL_RAG','FINANCIAL_KB'],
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
    P4_LOCAL_PREVIEW_STATE_DIR:profile+'/pg',P4_LOCAL_PREVIEW_WEB_PORT:String(webPort),
    P4_LOCAL_PREVIEW_API_PORT:String(webPort+1),P4_LOCAL_PREVIEW_PG_PORT:String(webPort+2),P4_LOCAL_PREVIEW_DIST_DIR:distDir,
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
  const read=async (expression,userGesture=false)=>{
    const result=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true,userGesture});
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
    })()`,true));
  }
  async function activateTab(label){
    await until(label,()=>read(`(()=>{
      const tab=[...document.querySelectorAll('[role=tab]')].find(element=>element.textContent.trim()===${JSON.stringify(label)});
      if(!tab)return false;
      if(tab.getAttribute('aria-selected')==='true')return true;
      tab.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
      return false;
    })()`)).catch(async error=>{
      const state=await read(`[...document.querySelectorAll('[role=tab]')].map(tab=>[tab.textContent,tab.getAttribute('aria-selected'),tab.getClientRects().length])`);
      throw Error(error.message+' '+JSON.stringify(state));
    });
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
  const railLineTop=await read('document.querySelector(".rail-nav").getBoundingClientRect().top');
  assert.equal(await read('document.querySelectorAll(".history-sidebar-scroll .nav-thread").length'),0);
  assert.equal(await read('Math.round(document.querySelector(".history-sidebar-scroll").getBoundingClientRect().height)'),342);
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
  await until('sidebar editor closed',()=>read('!document.querySelector("#preview-edit-title")'));
  await messageMenu('سلام');
  await click(submenu,'انتقال به پوشه');
  await choose(dialog+' select','پوشه آزمایش');
  await editButton('انتقال');
  await until('sidebar editor closed',()=>read('!document.querySelector("#preview-edit-title")'));
  await folderMenu('پوشه آزمایش');
  await click(submenu,'تغییر نام پوشه');
  await fill(dialog+' input','پوشه بازنام‌گذاری');
  await editButton('ذخیره');
  await until('sidebar editor closed',()=>read('!document.querySelector("#preview-edit-title")'));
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
  const unified=()=>read(`(()=>{
    const modal=document.querySelector('dialog.unified-modal[open]');
    if(!modal)return false;
    const rect=modal.getBoundingClientRect(), header=modal.querySelector('header').getBoundingClientRect();
    const footer=modal.querySelector('footer').getBoundingClientRect();
    const body=modal.querySelector('.unified-modal-body');
    return Math.abs((rect.left+rect.right)/2-innerWidth/2)<3&&Math.abs((rect.top+rect.bottom)/2-innerHeight/2)<3&&
      rect.height<=innerHeight*.88+2&&header.top>=rect.top&&footer.bottom<=rect.bottom&&getComputedStyle(body).overflowY==='auto';
  })()`);
  const fieldFor=async label=>await until(label,()=>read(`(()=>{const label=[...document.querySelectorAll('dialog[open] label')]
    .find(element=>element.textContent.trim()===${JSON.stringify(label)}&&element.htmlFor);
    return label?'[id='+JSON.stringify(label.htmlFor)+']':null;})()`));
  await click('.rail-nav button','داشبورد مالی من');
  const noNestedScroll=selector=>read(`(()=>[...document.querySelectorAll(${JSON.stringify(selector+' *')})]
    .filter(node=>!node.closest('dialog')&&!node.matches('textarea,pre,.financial-debt-table,.answer-markdown-table')&&node.getClientRects().length)
    .every(node=>!['auto','scroll'].includes(getComputedStyle(node).overflowY)))()`);
  assert.ok(await noNestedScroll('#coach-panel-profile'));
  await expectText('.context-strip','جبران کسری جریان نقد');
  await click('button[aria-label="ویرایش جریان نقد ماهانه"]');
  await expectText(dialog,'ویرایش جریان نقد ماهانه');
  const incomeInput=await fieldFor('درآمد ماهانه (تومان)');
  assert.ok(await unified());
  await fill(incomeInput,'۹۰۷۷۶۰۰۰');
  assert.equal(await read(query(incomeInput)+'.value'),'90,776,000');
  await expectText(dialog+' .money-field small','۹۰ میلیون و ۷۷۶ هزار تومان');
  assert.equal(await read('document.querySelectorAll("input[type=range]").length'),0);
  const expenseInput=await fieldFor('هزینهٔ ماهانه بدون اقساط (تومان)');
  await fill(expenseInput,'۰');
  await click(dialog+' [aria-label="انتخاب سریع هزینهٔ ماهانه بدون اقساط (تومان)"] button','+۵ میلیون');
  assert.equal(await read(query(expenseInput)+'.value'),'5,000,000');
  assert.equal(await read('document.querySelectorAll("dialog[open] .month-options").length'),0);
  await editButton('ذخیرهٔ تغییرات');
  await expectText('.finance-toast','اعداد مالی ثبت شدند.');
  assert.equal((await snapshot()).amounts.monthly_income_toman,'90776000');
  await expectText('.context-strip','تکمیل صندوق اضطراری');

  await click('button[aria-label="ویرایش مدل سه‌صندوقی"]');
  await expectText(dialog,'ویرایش مدل سه‌صندوقی');
  assert.ok(await unified());
  assert.equal(await read('document.querySelector("dialog[open]").textContent.includes("درآمد ماهانه (تومان)")'),false);
  await click(dialog+' .month-options button','۹ ماه');
  assert.equal(await read(query(await fieldFor('هدف صندوق اضطراری (ماه)'))+'.value'),'9');
  assert.ok(await read('Boolean(document.querySelector("dialog[open] .fund-editor details:not([open])"))'));
  await editButton('ذخیرهٔ تغییرات');
  await until('section saved',()=>read('!document.querySelector("dialog[open]")'));

  await click('button[aria-label="ویرایش جزئیات بودجه و ترازنامه"]');
  await expectText(dialog,'ردیف‌های بودجهٔ ماهانه');
  assert.ok(await unified());
  assert.equal(await read('document.querySelectorAll("dialog[open] .fund-editor").length'),0);
  await choose(dialog+' select','monthly_needs_amount');
  await fill(await fieldFor('نیاز ماهانه'),'۲۰۰۰۰۰۰');
  await editButton('ذخیرهٔ تغییرات');
  await until('section saved',()=>read('!document.querySelector("dialog[open]")'));
  await until('budget saved',()=>read(`fetch('/api/history/profile/memar-summary').then(r=>r.json()).then(data=>
    data.profile.monthly_needs_amount==='2000000'&&data.profile.emergency_months_target===9&&data.profile.monthly_income==='90776000')`));

  await click('button[aria-label="تنظیم پلهٔ من"]');
  await expectText(dialog,'پله‌ای را انتخاب کنید');
  await click(dialog+' input[type=radio]');
  await editButton('ثبت پلهٔ من');
  await expectText('.ladder-selected','پلهٔ انتخابی شما');
  await click('.finance-analysis button','مشاهدهٔ تحلیل کامل');
  await expectText(dialog,'نقاط قوت');
  await expectText(dialog,'گام‌های عملی');
  await editButton('بستن');

  const excel=profile+'/slice14.xlsx';
  execFileSync(process.env.P4_LOCAL_PYTHON??'/tmp/p4-local-python/bin/python',['-c',
    'from openpyxl import Workbook; import sys; w=Workbook(); s=w.active; s.title="بودجهٔ ماهانه"; s.append(["دسته","مبلغ واقعی"]); s.append(["درآمد ماهانه",42000000]); w.save(sys.argv[1])',excel]);
  await click('#coach-panel-profile header button','ورود از اکسل / سند');
  const {root}=await call('DOM.getDocument');
  const {nodeId}=await call('DOM.querySelector',{nodeId:root.nodeId,selector:'dialog[open] input[type=file]'});
  assert.ok(nodeId);
  await call('DOM.setFileInputFiles',{files:[excel],nodeId});
  await editButton('بارگذاری و پیش‌نمایش');
  const stagedIncome=await fieldFor('درآمد ماهانه');
  assert.ok(await unified());
  assert.equal(await read(query(stagedIncome)+'.value'),'42,000,000');
  assert.ok(await read(`Boolean(document.querySelector('dialog[open] [aria-label="انتخاب سریع درآمد ماهانه"] button'))`));
  await editButton('تأیید و ثبت نهایی');
  await expectText('.finance-toast','سند ثبت شد.');
  assert.equal(await read('Boolean(document.querySelector("dialog.unified-modal[open]"))'),false);
  assert.equal((await snapshot()).amounts.monthly_income_toman,'42000000');

  await newChat();
  await fill(input,'گر درآمد کسی ۴۵ میلیون تومان باشد چطور پس‌انداز کند؟');
  await enter();
  await reply('این سناریو فرضی است');
  assert.equal(await read(`Boolean(document.querySelector('[aria-label="پیشنهاد ثبت در پرونده"]'))`),false);
  await reply('۹٬۰۰۰٬۰۰۰ تومان');
  assert.equal(await read(`document.querySelectorAll('[data-testid="chat-ui-cards"] > *').length`),0);
  await fill(input,'درآمد ماهانه من ۴۵ میلیون تومان شد، ثبتش کن');
  await enter();
  await expectText('[aria-label="پیشنهاد ثبت در پرونده"]','۴۵ میلیون تومان');
  assert.equal((await snapshot()).amounts.monthly_income_toman,'42000000');
  await click('[aria-label="پیشنهاد ثبت در پرونده"] button','انصراف');
  assert.equal(await read('document.querySelectorAll(".profile-proposal").length'),0);
  assert.equal((await snapshot()).amounts.monthly_income_toman,'42000000');
  await fill(input,'درآمد ماهانه من ۴۵ میلیون تومان شد، ثبتش کن');
  await enter();
  await click('[aria-label="پیشنهاد ثبت در پرونده"] button','تأیید و ثبت');
  await expectText('.profile-proposal-saved','در پروندهٔ مالی ثبت شد.');
  assert.equal(await read('document.querySelectorAll(".profile-proposal-saved button").length'),0);
  const saved=await snapshot();
  assert.equal(saved.amounts.monthly_income_toman,'45000000');
  await expectText('.context-strip button',saved.snapshot.computed_metrics.score.toLocaleString('fa-IR'));

  await click('.rail-nav button','آزمون‌ها و ارزیابی');
  await expectText('#coach-panel-assessment','هنوز ارزیابی ثبت نشده است.');
  await expectText('.assessment-catalog','سنجش سلامت و سواد مالی');
  assert.ok(await noNestedScroll('#coach-panel-assessment'));
  assert.ok(await read(`[...document.querySelectorAll('.assessment-catalog article')]
    .find(card=>card.textContent.includes('سنجش سلامت و سواد مالی')).textContent.includes('شروع نشده')`));
  assert.equal(await read('document.querySelector(".assessment-catalog").textContent.includes("خودارزیابی پلکان")'),false);
  const assessmentCard=label=>until(label,()=>read(`(()=>{
    const card=[...document.querySelectorAll('.assessment-catalog article')].find(item=>item.textContent.includes(${JSON.stringify(label)}));
    if(!card)return false;
    card.querySelector('button').click();return true;
  })()`));
  const wheelCard=()=>assessmentCard('خودآزمایی ۲۴سؤالی');
  const wizard='.assessment-wizard';
  const wizardButton=(label)=>click(wizard+' button',label);
  const option=()=>click(wizard+' input[type=radio]');
  await wheelCard();
  await expectText(wizard,'سؤال ۱ از ۲۴');
  assert.equal(await read('document.querySelectorAll(".assessment-wizard :is(legend,progress,fieldset)").length'),0);
  await wizardButton('بعدی');
  await expectText(wizard,'سؤال ۲ از ۲۴');
  await option();
  await wizardButton('بعدی');
  await expectText(wizard,'سؤال ۳ از ۲۴');
  await wizardButton('قبلی');
  await expectText(wizard,'سؤال ۲ از ۲۴');
  assert.equal(await read('document.querySelector(".assessment-wizard").textContent.includes("ذخیره شد")'),false);
  assert.ok(await read(`(()=>{
    const button=document.querySelector('.assessment-wizard > button'),panel=button.closest('.coach-panel');
    return button.getBoundingClientRect().top>=panel.getBoundingClientRect().top;
  })()`));
  await click('.rail-course-list a[href="#academy/financial"]');
  await expectText(dialog,'خروج از آزمون');
  assert.ok(await unified());
  await editButton('ادامهٔ آزمون');
  await expectText(wizard,'سؤال ۲ از ۲۴');
  await wizardButton('بازگشت به آزمون‌ها');
  await editButton('خروج بدون ذخیره');
  await wheelCard();
  await expectText(wizard,'سؤال ۱ از ۲۴');
  await wizardButton('بعدی');
  assert.equal(await read('document.querySelectorAll(".assessment-wizard input:checked").length'),0);
  await option();
  await click('.rail-nav button','داشبورد مالی من');
  await editButton('ذخیره و خروج');
  await expectText('.dashboard-overview','امتیاز سلامت مالی');
  await click('.rail-nav button','آزمون‌ها و ارزیابی');
  await wheelCard();
  await expectText(wizard,'سؤال ۱ از ۲۴');
  await wizardButton('بعدی');
  assert.equal(await read('document.querySelectorAll(".assessment-wizard input:checked").length'),1);
  for(let step=2;step<24;step++)await wizardButton('بعدی');
  await wizardButton('ثبت نهایی آزمون');
  await expectText(wizard,'سؤال ۱ هنوز بی‌پاسخ است');
  for(let step=1;step<=24;step++){
    if(step!==2)await option();
    if(step<24)await wizardButton('بعدی');
  }
  await wizardButton('ثبت نهایی آزمون');
  await expectText('.assessment-result','گزارش تحلیلی و برنامهٔ پیشنهادی');
  assert.equal(await read('document.querySelectorAll(".assessment-result svg text").length'),6);
  assert.equal(await read('document.querySelectorAll(".wheel-domains > div").length'),6);
  assert.ok(await read('document.querySelector(".assessment-result svg").textContent.includes("خرج و")'));
  await wizardButton('بازگشت به آزمون‌ها');

  await click('.assessment-summary button','مشاهدهٔ تحلیل کامل');
  await expectText(dialog,'گزارش تحلیلی و برنامهٔ پیشنهادی');
  await editButton('بستن');

  await assessmentCard('ارزیابی رضایت شغلی');
  for(const [index,phrase] of ['جذابیت خودِ کارتان','سرپرست مستقیم','تناسب حقوق','همکاران خود','ارتقای شغلی','ادامهٔ همکاری'].entries()){
    await expectText(wizard+' .wizard-question h4',phrase);
    if(index===0)await fill(wizard+' .satisfaction-controls input','۸۷');
    else await click(wizard+' .satisfaction-controls button','۸۰');
    if(index<5)await wizardButton('بعدی');
  }
  await wizardButton('ثبت نهایی آزمون');
  await expectText('.assessment-result','گزارش تحلیلی و برنامهٔ پیشنهادی');
  await expectText('.wheel-domains','۸۷٪');
  assert.equal(await read('document.querySelectorAll(".assessment-result svg text").length'),6);
  await wizardButton('بازگشت به آزمون‌ها');

  await click('.rail-nav button','برنامه اقدام و کاربرگ‌ها');
  await click('.actions-heading button','ساخت برنامهٔ پیشنهادی');
  await until('actions generated',()=>read('document.querySelectorAll(".coach-actions .action-effect").length>0'));
  assert.ok(await noNestedScroll('#coach-panel-actions'));
  await click('.coach-actions input[type=checkbox]');
  await expectText('.action-progress','۱ از');
  await until('purchase worksheet',()=>read(`(()=>{
    const card=[...document.querySelectorAll('.worksheet-grid article')].find(item=>item.textContent.includes('فیلتر خرید'));
    if(!card)return false;
    card.querySelector('button').click();return true;
  })()`));
  const purchaseInput=await fieldFor('مبلغ خرید به تومان');
  assert.ok(await unified());
  await fill(purchaseInput,'یغا');
  assert.equal(await read(query(purchaseInput)+'.value'),'');
  await expectText(dialog+' .money-field','مبلغ را با رقم وارد کنید.');
  assert.equal(await read('document.querySelector("dialog[open]").textContent.includes("invalid currency amount")'),false);
  await editButton('۵ میلیون');
  assert.equal(await read(query(purchaseInput)+'.value'),'5,000,000');
  await fill(purchaseInput,'۳۰۰۰۰۰۰');
  assert.equal(await read(query(purchaseInput)+'.value'),'3,000,000');
  await editButton('محاسبه و ذخیرهٔ کاربرگ');
  await expectText(dialog,'کاربرگ ذخیره شد.');
  assert.equal(await read('document.querySelectorAll(".purchase-result .coach-metrics > div").length'),3);
  assert.equal(await read('new Set([...document.querySelectorAll(".purchase-result .coach-metrics > div")].map(card=>card.offsetWidth)).size'),1);
  assert.equal(await read('document.querySelector("dialog[open]").textContent.includes("ارسال به کارتابل متخصص")'),false);
  await editButton('بستن');
  assert.ok(await read(`(()=>{
    const tree=document.querySelector('.history-sidebar-scroll');
    const nav=document.querySelector('.rail-nav');
    const hit=nav.getBoundingClientRect();
    const rows=document.createElement('div');
    rows.style.height='3000px';
    tree.append(rows);
    const expanded=nav.getBoundingClientRect();
    const valid=tree.scrollHeight>tree.clientHeight&&expanded.bottom<innerHeight&&Math.abs(expanded.top-hit.top)<1;
    rows.remove();
    return valid;
  })()`));
  assert.ok(Math.abs((await read('document.querySelector(".rail-nav").getBoundingClientRect().top'))-railLineTop)<1);
  const financialLink='.rail-course-list a[href="#academy/financial"]';
  const chatBack='بازگشت به چت مربی هوشمند';
  async function visibleRail(width,check){
    if(width<=1024)await click('.history-mobile-toggle');
    await until('complete course list and account in the sidebar',()=>read(`(()=>{
      const rail=document.querySelector('.nav-rail');
      const room=rail.querySelector('.rail-content').getBoundingClientRect();
      const account=rail.querySelector('.account-trigger').getBoundingClientRect();
      const links=[...rail.querySelectorAll('.rail-course-list a')];
      const nav=[...rail.querySelectorAll('.rail-nav button,.rail-course-list a')];
      return links.length===2&&links.some(link=>link.textContent.includes('سواد مالی'))&&
        links.some(link=>link.textContent.includes('تربیت مربی'))&&links.every(link=>{
          const badge=link.querySelector('bdi'),row=link.getBoundingClientRect();
          return badge?.textContent.includes('٪')&&badge.getBoundingClientRect().left>=row.left;
        })&&account.height>=43&&account.bottom<=innerHeight+1&&nav.every(item=>{
          const frame=item.getBoundingClientRect();
          return frame.height>=43&&frame.top>=room.top-1&&frame.bottom<=Math.min(room.bottom,account.top)+1&&
            frame.left>=room.left-1&&frame.right<=room.right+1&&item.scrollWidth<=item.clientWidth+1;
        });
    })()`)).catch(async error=>{
      const state=await read(`[location.hash,innerHeight,...[...document.querySelectorAll('.rail-content,.history-sidebar-scroll,.rail-nav button,.rail-course-list a,.account-trigger')].map(node=>{
        const {top,bottom,width,height}=node.getBoundingClientRect();
        return [node.ariaLabel??node.textContent.trim().slice(0,40),top,bottom,width,height,node.scrollWidth,node.clientWidth];
      })]`);
      throw Error(error.message+' '+JSON.stringify(state));
    });
    await check?.();
    if(width<=1024)await click('.history-mobile-close');
  }
  async function checkRail(width,active){
    await visibleRail(width,()=>until('active course '+active,()=>read(`(()=>{
      const current=document.querySelector('.rail-nav [aria-current="page"]');
      const expected=document.querySelector('.rail-course-list a[href="#academy/${active}"]');
      return current===expected&&current?.getClientRects().length&&
        getComputedStyle(current).backgroundColor!=='rgba(0, 0, 0, 0)';
    })()`)));
  }
  async function checkAcademyFrame(){
    assert.ok(await read('document.documentElement.scrollWidth<=innerWidth'));
    assert.ok(await read('!document.querySelector(".academy-course-corner,.workspace-heading .focus-toggle,.workspace-heading .lucide-maximize")'));
    assert.equal(await read('getComputedStyle(document.querySelector("#coach-panel-learning")).scrollbarWidth'),'none');
    assert.ok(await noNestedScroll('#coach-panel-learning'));
  }
  async function checkFullscreen(){
    const videoButton='.course-video button[aria-label="تمام‌صفحه"]';
    const videoGeometry=await read(`(()=>{
      const video=document.querySelector('.course-video'),button=document.querySelector(${JSON.stringify(videoButton)});
      const frame=video.getBoundingClientRect(),control=button.getBoundingClientRect();
      const first=document.querySelector('.academy-chapter button')?.getBoundingClientRect();
      const pageBottom=document.querySelector('#coach-panel-learning').getBoundingClientRect().bottom;
      const compact=Math.abs(frame.width/frame.height-16/9)<.02&&frame.height<=307&&getComputedStyle(video).backgroundImage.includes('linear-gradient');
      return {compact,next:!first||first.top>=frame.bottom&&first.top-frame.bottom<=138&&first.bottom<=pageBottom+1,
        contained:control.left>=frame.left&&control.right<=frame.right&&control.bottom<=frame.bottom&&
        control.bottom>=frame.bottom-65&&control.width>=44&&control.height>=44,
        measurements:[frame.width,frame.height,frame.bottom,first?.top,first?.bottom,pageBottom,innerHeight]};
    })()`);
    assert.ok(videoGeometry.compact&&videoGeometry.next&&videoGeometry.contained,JSON.stringify(videoGeometry));
    await click(videoButton);
    await until('video entered fullscreen',()=>read('document.fullscreenElement?.matches(".course-video")'));
    await click(videoButton);
    await until('video exited fullscreen',()=>read('!document.fullscreenElement'));
  }
  async function coachFlow(width){
    const status='.context-strip';
    await click(status+' button','سنجش سریع ۹۰ثانیه‌ای');
    await expectText(dialog,'مرحلهٔ ۱ از ۵');
    await editButton('فشار اقساط');
    await editButton('ادامه');
    for(const [index,value] of ['۳۰٬۰۰۰٬۰۰۰','٢٢٠٠٠٠٠٠','5000000','۱۰۰۰۰۰۰'].entries()){
      await fill(dialog+' .money-field input',value);
      await until('amount rendered as words',()=>read(`Boolean(document.querySelector('${dialog} .money-field small')?.textContent.includes('تومان'))`));
      await editButton(index===3?'ثبت و مشاهدهٔ نتیجه':'ادامه');
    }
    await expectText('[data-widget=financial_health]','سلامت مالی');
    await expectText('[data-widget=action_checklist]','اقدام‌های هفته');
    const checkbox='[data-widget=action_checklist] input:not(:checked)';
    if(!await read('Boolean('+query(checkbox)+')')){
      await click('[data-widget=action_checklist] input:checked');
      await until('unchecked task',()=>read('Boolean('+query(checkbox)+')'));
    }
    const before=await read(`[...document.querySelectorAll('.context-strip button')].find(button=>button.textContent.includes('اقدام‌های هفته')).textContent`);
    await click(checkbox);
    await until('week chip updated',()=>read(`[...document.querySelectorAll('.context-strip button')].find(button=>button.textContent.includes('اقدام‌های هفته')).textContent!==${JSON.stringify(before)}`));
    await click('[data-widget=financial_health] button','ویرایش در داشبورد');
    await expectText('#coach-panel-profile','۳۰٬۰۰۰٬۰۰۰');
    if(width<=1024)await click('.history-mobile-toggle');
    await newChat();
    await fill(input,'امروز ۳ میلیون برای صندوق اضطراری کنار گذاشتم');
    await click('.history-compose button[type=submit]');
    await expectText('[data-widget=snapshot_delta]','۴٬۰۰۰٬۰۰۰');
    assert.ok(await read('!document.querySelector(".academy-chat")'));
    const sms=await read(`(async()=>{
      const response=await fetch('/api/coach/events/ingest',{
        method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':'preview'},
        body:JSON.stringify({source:'sms',text:'برداشت: ۵٬۰۰۰ ریال',idempotency_key:'browser-sms-${width}'})
      });
      return response.json();
    })()`);
    assert.equal(sms.widgets?.[0]?.score_change,0);
    assert.ok(await read('document.documentElement.scrollWidth<=innerWidth'));
  }
  async function visitAcademy(width,complete=false){
    if(width<=1024){
      assert.ok(await read('Boolean(document.querySelector(".history-mobile-toggle .lucide-menu"))'));
      await click('.history-mobile-toggle');
      await until('drawer collapse arrow',()=>read('Boolean(document.querySelector(".nav-rail.is-mobile-open .history-mobile-close .lucide-arrow-right-to-line"))'));
      await click('.history-mobile-close');
      await click('.mobile-nav button','دوره‌ها');
    }else{
      await click('.rail-collapse');
      await until('icon rail 60px and Menu',()=>read('Math.round(document.querySelector(".nav-rail").getBoundingClientRect().width)===60&&Boolean(document.querySelector(".rail-collapse .lucide-menu"))'));
      await click('.rail-collapse');
      await until('expanded rail 260px and arrow',()=>read('Math.round(document.querySelector(".nav-rail").getBoundingClientRect().width)===260&&Boolean(document.querySelector(".rail-collapse .lucide-arrow-right-to-line"))'));
      await click('.rail-nav button','دوره‌های آموزشی');
    }
    await expectText('.academy-course h2','سواد مالی');
    await expectText('.academy-course','مسیر پیشنهادی یادگیری');
    await click('.academy-course button','ویرایش ترجیحات مربی');
    await until('preferences dialog',()=>read('Boolean(document.querySelector("dialog[open] [aria-label=\'سبک پاسخ\']"))'));
    assert.ok(await read('document.querySelector("dialog[open]").getBoundingClientRect().right<=innerWidth+1'));
    await click('dialog[open] button','کوتاه');
    await click('dialog[open] button','ذخیرهٔ ترجیحات');
    await expectText('.academy-course [role=status]','ترجیحات ذخیره شد.');
    await read('document.querySelector("#coach-panel-learning").scrollTop=0;true');
    await click('.academy-course button','ویرایش ترجیحات مربی');
    assert.ok(await read('[...document.querySelectorAll("dialog[open] button")].some(button=>button.textContent==="کوتاه"&&button.getAttribute("aria-pressed")==="true")'));
    await click('dialog[open] button','معمولی');
    await click('dialog[open] button','ذخیرهٔ ترجیحات');
    await expectText('.academy-course [role=status]','ترجیحات ذخیره شد.');
    await read('document.querySelector("#coach-panel-learning").scrollTop=0;true');
    await checkAcademyFrame();
    await checkRail(width,'financial');
    assert.ok(await read('!document.querySelector(".academy-chat,.academy-compose")'));
    for(const [code,title,count] of [['financial','سواد مالی',8],['coaching','تربیت مربی',5]]){
      if(width<=1024)await click('.history-mobile-toggle');
      await click('.rail-course-list a[href="#academy/'+code+'"]');
      await expectText('.academy-course h2',title);
      await checkAcademyFrame();
      await checkRail(width,code);
      assert.equal(await read('document.querySelectorAll(".academy-chapter").length'),count);
      await checkFullscreen();
      await click('.academy-chapter button');
      await click('.academy-display button','نمای مربعی');
      assert.ok(await read('Boolean(document.querySelector(".academy-chapter[data-state=open] .academy-lessons.square"))'));
      await click('.academy-display button','نمای خطی');
    }
    await read('location.hash="#academy/financial/debt/debt"; true');
    await expectText('.academy-lesson h2','مدیریت اعتبار');
    await checkAcademyFrame();
    await checkRail(width,'financial');
    await checkFullscreen();
    if(complete){
      await click('.academy-lesson button','ثبت تکمیل درس');
      await expectText('.academy-lesson button','درس تکمیل شد');
      await click('.academy-lesson a','ورود به آزمون فصل');
      await expectText('.academy-quiz-page','آزمون فصل');
      for(const [index,answer] of [1,0,2].entries())await click('.learning-question:nth-child('+(index+1)+') label:nth-of-type('+(answer+1)+') input');
      await click('.academy-quiz-page button','ثبت نتیجهٔ آزمون');
      await expectText('.academy-quiz-page [role=status]','قبول شدید');
      await expectText(financialLink,'۱۱٪');
      await read('location.hash="#academy/financial/debt/debt"; true');
      await expectText('.academy-lesson h2','مدیریت اعتبار');
    }
    await click('.academy-lesson a','پرسش از مربی هوشمند دربارهٔ این درس');
    await until('lesson context in main chat',()=>read('location.hash==="#coach/financial/debt/debt"&&Boolean(document.querySelector("#coach-panel-chat .preview-question"))'));
    await fill(input,'برای این درس یک تمرین بده.');
    await click('.history-compose button[type=submit]');
    await expectText('[data-widget=micro_quiz]','مدیریت اعتبار');
    await click('[data-widget=micro_quiz] button');
    await expectText('[data-widget=micro_quiz] [role=status]','پاسخ');
    await click('[data-widget=micro_quiz] a','باز کردن درس کامل');
    await expectText('.academy-lesson h2','مدیریت اعتبار');
    await click('.academy-buttons a',chatBack);
    await until('back to main chat',()=>read('Boolean(document.querySelector("#coach-panel-chat .preview-question"))'));
  }
  await visitAcademy(1440,true);
  await click('.nav-new-chat');
  // The parity suite above deliberately simulates a failed fetch. Measure errors only in the clean matrix.
  const browserErrors=[];
  ws.addEventListener('message',event=>{
    const {method,params}=JSON.parse(event.data);
    if(method==='Runtime.exceptionThrown'){
      browserErrors.push(params.exceptionDetails.exception?.description??params.exceptionDetails.text);
    }else if(method==='Runtime.consoleAPICalled'&&params.type==='error'){
      browserErrors.push(params.args.map(arg=>arg.value??arg.description).join(' '));
    }else if(method==='Log.entryAdded'&&params.entry.level==='error'){
      browserErrors.push(params.entry.text);
    }
  });
  await call('Runtime.enable');
  await call('Log.enable');
  await call('Log.clear');
  // CDP may replay pre-enable exceptions. Let that buffered delivery finish before loading the matrix.
  await call('Runtime.evaluate',{expression:'0'});
  browserErrors.length=0;

  async function loadHistory(count){
    const threads=Array.from({length:count},(_,index)=>({
      id:(index+1).toString(16).padStart(32,'0'),
      title:'گفت‌وگوی آزمایشی '+(index+1),
      turns:[{id:'viewport-'+index,question:'سلام',reply:'سلام، خوش آمدید!'}],
    }));
    const saved=JSON.stringify({actor:'member-1',threads:{'member-1':threads},folders:{'member-1':[]},selections:{}});
    // Install test data before hydration so the previous page's pagehide handler cannot overwrite it.
    const {identifier}=await call('Page.addScriptToEvaluateOnNewDocument',{
      source:`sessionStorage.setItem('phase4-preview-history-v1',${JSON.stringify(saved)});`,
    });
    try{
      const loaded=new Promise(resolve=>{
        const listener=event=>{
          if(JSON.parse(event.data).method!=='Page.loadEventFired')return;
          ws.removeEventListener('message',listener);
          resolve();
        };
        ws.addEventListener('message',listener);
      });
      await call('Page.navigate',{url:origin+'/phase4-preview'});
      await loaded;
      await until('history '+count,()=>read(`Boolean(document.querySelector('.preview-question')) &&
        document.querySelectorAll('.history-sidebar-scroll .nav-thread').length===${count}`));
    }finally{
      await call('Page.removeScriptToEvaluateOnNewDocument',{identifier});
    }
  }
  await call('Page.enable');
  await loadHistory(0);
  const emptyAnchor=await read('document.querySelector(".rail-nav").getBoundingClientRect().y');
  await loadHistory(6);
  const fullAnchor=await read('document.querySelector(".rail-nav").getBoundingClientRect().y');
  assert.ok(await read('document.querySelector(".account-trigger").getBoundingClientRect().bottom<=innerHeight'));

  const matrixFailures=[];
  const surfaces=[
    ['chat','مربی','',input],
    ['profile','داشبورد','داشبورد مالی من','.funds-overview .financial-edit:not(:disabled)'],
    ['assessment','آزمون','آزمون‌ها و ارزیابی','.assessment-summary button'],
    ['actions','اقدام‌ها','برنامه اقدام و کاربرگ‌ها','.coach-actions li'],
    ['learning','دوره‌ها','دوره‌های آموزشی','.academy-course .course-video'],
  ];
  for(const [width,height] of [[1440,900],[768,1024],[390,844]]){
    const failing=[];
    const firstError=width===1440?0:browserErrors.length;
    const edges=[];
    await call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<821});
    for(const [key,mobileLabel,desktopLabel,ready] of surfaces){
      if(width<821)await click('.mobile-nav button',mobileLabel);
      else if(key==='chat')await newChat();
      else await click('.rail-nav button',desktopLabel);
      const selector='#coach-panel-'+key;
      await until(key+' viewport page',()=>read(`Boolean(document.querySelector(${JSON.stringify(selector+' '+ready)}))`));
      await visibleRail(width);
      const scrollSelector=key==='chat'?selector+' .history-message-pane':selector;
      const left=await read(query(scrollSelector)+'.getBoundingClientRect().left');
      edges.push(left);
      if(Math.abs(left)>2)failing.push(key+': outer scroll left is '+left);
      if(width===1440&&key!=='chat'&&key!=='learning'){
        const gutterScrolls=await read(`(()=>{
          const scroll=${query(scrollSelector)};
          const content=scroll.querySelector('.coach-panel');
          scroll.scrollTop=0;
          const spacer=document.createElement('div');
          spacer.style.height='1200px';
          content.append(spacer);
          const frame=scroll.getBoundingClientRect();
          const x=frame.left+24;
          const hit=document.elementFromPoint(x,(frame.top+frame.bottom)/2);
          const outsideCards=x<content.getBoundingClientRect().left;
          if(hit===scroll)hit.scrollBy({top:180,behavior:'instant'});
          const moved=scroll.scrollTop===180;
          spacer.remove();
          scroll.scrollTop=0;
          return outsideCards&&moved;
        })()`);
        if(!gutterScrolls)failing.push(key+': gutter does not belong to the full-width scroller');
      }
      const problems=await read(`(()=>{
        const panel=document.querySelector(${JSON.stringify(selector)});
        const shell=document.querySelector('.preview-shell');
        const mobile=${width===390};
        const problems=[];
        const visible=node=>node.getClientRects().length&&getComputedStyle(node).visibility!=='hidden'&&!node.closest('dialog');
        const rectFits=node=>{
          const rect=node.getBoundingClientRect();
          return rect.left>=-1&&rect.top>=-1&&rect.right<=innerWidth+1&&rect.bottom<=innerHeight+1;
        };
        if(innerWidth!==${width}||document.documentElement.scrollWidth>innerWidth)problems.push('horizontal overflow or wrong viewport');
        if(Math.abs(shell.getBoundingClientRect().height-innerHeight)>1)problems.push('shell height');
        if(!document.querySelector('.context-strip').textContent.includes('اولویت فعلی'))problems.push('current priority did not render');
        const primary=panel.querySelector('.history-message-pane')??panel;
        if(!['auto','scroll'].includes(getComputedStyle(primary).overflowY))problems.push('missing primary scroller');
        if(getComputedStyle(primary).scrollbarWidth!=='none'||getComputedStyle(document.querySelector('.history-sidebar-scroll')).scrollbarWidth!=='none')problems.push('scrollbar visible');
        const nested=[...panel.querySelectorAll('*')].filter(node=>node!==primary&&visible(node)&&
          ['auto','scroll'].includes(getComputedStyle(node).overflowY)&&
          !node.matches('textarea,pre,.answer-markdown-table'));
        if(nested.length)problems.push('nested scrolling: '+nested.map(node=>node.className||node.tagName).join(', '));
        for(const node of document.querySelectorAll('.workspace-heading,.workspace-heading button,.mobile-nav button,.history-compose button')){
          if(visible(node)&&(!rectFits(node)||node.matches('button')&&node.scrollWidth>node.clientWidth+1))
            problems.push('clipped shell control: '+node.textContent.trim());
        }
        const controls=[...panel.querySelectorAll('button,summary,.profile-connection'),...document.querySelectorAll('.workspace-heading button,.mobile-nav button')];
        if(mobile){
          const undersized=controls.filter(node=>visible(node)&&!node.disabled&&
            (node.getBoundingClientRect().width<43.5||node.getBoundingClientRect().height<43.5));
          if(undersized.length)problems.push('touch targets: '+undersized.map(node=>node.textContent.trim()).join(', '));
          for(const grid of panel.querySelectorAll('.dashboard-grid,.coach-metrics')){
            if(visible(grid)&&getComputedStyle(grid).gridTemplateColumns.split(' ').length>1)problems.push('multi-column mobile grid: '+grid.className);
          }
        }
        for(const control of panel.querySelectorAll('button,summary')){
          if(!visible(control)||control.disabled)continue;
          control.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
          const rect=control.getBoundingClientRect();
          const clip=control.closest('.coach-scroll,.history-message-pane')?.getBoundingClientRect();
          if(!rectFits(control)||(clip&&(rect.top<clip.top-1||rect.bottom>clip.bottom+1)))
            problems.push('unreachable control: '+control.textContent.trim());
        }
        panel.scrollTop=0;
        return [...new Set(problems)];
      })()`);
      failing.push(...problems.map(problem=>key+': '+problem));

      if(key==='assessment'){
        await activateTab('آزمون‌های دوره‌ها');
        await expectText('[aria-label="آزمون‌های دوره‌ها"]','سواد مالی');
        await expectText('[aria-label="آزمون‌های دوره‌ها"]','تربیت مربی');
        assert.equal(await read(`document.querySelectorAll('[aria-label="آزمون‌های دوره‌ها"] a[href^="#academy/"]').length`),15);
        await activateTab('ارزیابی‌های مالی');
      }

      const modalTrigger={profile:'button[aria-label="ویرایش جریان نقد ماهانه"]',
        assessment:'.assessment-summary button',actions:'.worksheet-grid button'}[key];
      if(modalTrigger){
        await click(modalTrigger);
        await until('modal at '+width+' '+key,()=>read(`Boolean(document.querySelector('dialog.unified-modal[open]'))`));
        const modalProblems=await read(`(()=>{
          const dialog=document.querySelector('dialog.unified-modal[open]');
          const frame=dialog.getBoundingClientRect(), body=dialog.querySelector('.unified-modal-body');
          const boxes=[dialog,dialog.querySelector('header'),...dialog.querySelectorAll('header button,footer button')];
          const problems=[];
          for(const node of boxes){
            const rect=node.getBoundingClientRect();
            if(rect.left<0||rect.right>innerWidth+1||rect.top<0||rect.bottom>innerHeight+1||
              rect.top<frame.top-1||rect.bottom>frame.bottom+1)problems.push('clipped modal '+node.tagName);
            if(${width===390}&&node.tagName==='BUTTON'&&(rect.width<43.5||rect.height<43.5))problems.push('small modal button '+node.textContent);
          }
          if(${width===390}&&[...body.querySelectorAll('button,summary')].some(node=>
            node.getClientRects().length&&!node.disabled&&(node.offsetWidth<44||node.offsetHeight<44)))problems.push('small control inside modal body');
          if(body.scrollWidth>body.clientWidth+1)problems.push('modal body horizontal overflow');
          if(frame.height>innerHeight*.88+2)problems.push('modal height exceeds 88dvh');
          if(document.documentElement.scrollWidth>innerWidth)problems.push('modal widened page');
          return problems;
        })()`);
        failing.push(...modalProblems.map(problem=>key+': '+problem));
        await click('dialog[open] button[aria-label="بستن پنجره"]');
        await until('modal closed',()=>read('!document.querySelector("dialog[open]")'));
      }
    }
    if(width<=1024)await click('.history-mobile-toggle');
    await newChat();
    await coachFlow(width);
    if(width<=1024)await click('.history-mobile-toggle');
    await newChat();
    await visitAcademy(width);
    if(width<=1024)await click('.history-mobile-toggle');
    await newChat();
    failing.push(...browserErrors.slice(firstError).map(error=>'console: '+error));
    if(width===1440&&Math.abs(emptyAnchor-fullAnchor)>.5)failing.push('sidebar divider moved from '+emptyAnchor+' to '+fullAnchor);
    console.log(`Viewport ${width}×${height}: ${failing.length?'FAIL '+failing.join(' | '):'PASS (5 main pages plus course and lesson, zero console errors, scroll left '+edges.join('/')+' px)'}`);
    matrixFailures.push(...failing.map(issue=>width+'×'+height+' '+issue));
  }
  assert.deepEqual(matrixFailures,[]);
  console.log(`Chrome sidebar divider 0 → 6 threads: ${emptyAnchor}px → ${fullAnchor}px`);
  console.log('PASS: Chrome preview composer, concurrent sends, retry, clipboard, folders, history, cards, role isolation, dashboard, assessment, unified modals, wizard drafts, reports, amount validation and chat privacy.');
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
