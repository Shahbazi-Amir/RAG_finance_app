// Loopback-only browser coverage. History reads and the failed Send are fixtures.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const base = new URL(process.env.HISTORY_BROWSER_BASE ?? 'http://127.0.0.1:3000');
assert.equal(base.hostname, '127.0.0.1');
assert.equal(base.protocol, 'http:');
const playwright = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const engine = process.env.HISTORY_BROWSER_ENGINE ?? 'chromium';
const expectCitations=process.env.UI_SHOW_RESPONSE_CITATIONS?.trim().toLowerCase()==='true';
const expectDuration=process.env.UI_SHOW_RESPONSE_DURATION?.trim().toLowerCase()==='true';
assert.ok(['chromium', 'firefox', 'webkit'].includes(engine));
const registry = JSON.parse(await readFile(new URL(
  '../../../../packages/contracts/fixtures/product.v1.cases.json', import.meta.url), 'utf8'));
const fixture = id => structuredClone(registry.cases.find(entry =>
  entry.case_id === id && entry.expected_valid).document);
const titles = ['گفت‌وگوی اول', 'گفت‌وگوی دوم'];
const ids = ['conv_browser_first', 'conv_browser_second'];
const browser = await playwright[engine].launch({
  executablePath: engine === 'chromium' ? process.env.CHROMIUM_EXECUTABLE : undefined,
});
const context = await browser.newContext({viewport: {width: 1280, height: 800}});
let availability = 'ready';
let threadOffline = false;
let writes = 0;
let finishSend;
let acceptedSend = null;
let historyReady = false;
let engineBusy = false;
let expectedRetry = null;
let detailSidebar = false;
try {
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  await page.route('**/api/product-capabilities', route=>route.fulfill({json:{
    kind:'ui_runtime_capabilities',contract_version:'ui.runtime_capabilities.v2',
    send_mode:'LIVE_DISPATCH',engine_available:true,generation_available:true
  }}));
  await page.route('**/api/history/**', async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (req.method() !== 'GET') {
      writes++;
      if(engineBusy&&path.endsWith('/messages')){
        return route.fulfill({status:503,headers:{'Retry-After':'5'},
          json:{kind:'error_response',contract_version:'product.v1',request_id:'busy_fixture',
            trace_id:'busy_trace',error:{category:'technical',code:'ENGINE_BUSY',message:'History unavailable.'}}});
      }
      if (acceptedSend&&path.endsWith('/messages')) {
        const request=req.postDataJSON();
        if(expectedRetry)assert.equal(new URL(req.url()).searchParams.get('retry'),expectedRetry);
        return route.fulfill({status:202,json:{
          ...fixture('valid_send_message_receipt'),
          requested_conversation_id:request.requested_conversation_id,
          resolved_conversation_id:ids[1],
          client_message_id:request.client_message_id,
          idempotency_key:request.idempotency_key,
          message_id:acceptedSend.id,
        }});
      }
      if(path.endsWith('/messages'))await new Promise(resolve=>{finishSend=resolve;});
      await route.fulfill({status:503}).catch(()=>undefined);
    } else if(path.endsWith('/daily-quota')){
      await route.fulfill({json:{limit:100,remaining:99}});
    } else if(path.includes('/message-requests/')){
      await route.fulfill({status:503});
    } else if (path.endsWith('/conversations')) {
      if (availability === 'offline') return route.fulfill({status: 503});
      if (availability === 'revoked') return route.fulfill({status: 401});
      const doc = fixture('valid_paginated_conversations');
      doc.items = ids.map((id, index) => ({...fixture('valid_conversation'),
        conversation_id: id, title: titles[index],
        created_at: `2026-01-0${2 - index}T00:00:00Z`, updated_at: '2026-01-02T00:00:00Z'}));
      Object.assign(doc.page, {limit: Number(new URL(req.url()).searchParams.get("limit")), has_more: true, next_cursor: 'browser_cursor'});
      await route.fulfill({json: doc});
    } else {
      const id = path.split('/').at(-2);
      assert.ok(ids.includes(id));
      if(threadOffline&&id===ids[1])return route.fulfill({status:503});
      const doc = fixture('valid_history_messages_page');
      doc.conversation_id = id;
      doc.items = [{...fixture('valid_user_message'), conversation_id: id,
        text: 'پیام ' + titles[ids.indexOf(id)] + ' ABC-123'}];
      if(id===ids[1]){
        for(let index=0;index<10;index++)doc.items.push({...doc.items[0],
          message_id:'msg_scroll_fixture_'+index,text:('متن آزمایشی برای بررسی اسکرول. ').repeat(18)});
      }
      doc.answers = [];
      if(id===ids[1]&&detailSidebar)doc.conversation_sidebar={
        title:'۱۳',folder_id:'1'.repeat(32),pinned_at:null,
      };
      doc.staging_live_answers = {[doc.items[0].message_id]:{
        state:id===ids[0]?'REVIEW_REQUIRED':'UNKNOWN',outcome:null,claims:[]
      }};
      if(id===ids[1]&&acceptedSend?.id==='msg_scroll_fixture_9')
        doc.staging_live_answers[acceptedSend.id]={state:'UNKNOWN',outcome:null,claims:[]};
      if(id===ids[1]&&acceptedSend){
        const item={...fixture('valid_user_message'),conversation_id:id,message_id:acceptedSend.id,
          created_at:'2026-02-02T00:00:00Z',text:acceptedSend.question};
        if(!doc.items.some(message=>message.message_id===item.message_id))doc.items.push(item);
        if(historyReady)doc.staging_live_answers[item.message_id]=acceptedSend.result;
      }
      Object.assign(doc.page, {limit: 30, has_more: false, next_cursor: null});
      await route.fulfill({json: doc});
    }
  });
  await page.goto(new URL('/history', base).href);
  const nav = page.getByRole('navigation', {name: 'مکالمات ثبت‌شده'});
  const log = page.getByRole('log', {name: 'پیام‌های گفت‌وگوی انتخاب‌شده'});
  const first = nav.getByRole('button', {name: titles[0]});
  const second = nav.getByRole('button', {name: titles[1]});
  await first.waitFor();
  await log.getByText('پاسخ قابل‌استفاده برنگشت',{exact:true}).waitFor();
  assert.equal(await log.getByTestId('live-technical-error').getAttribute('data-error-code'),'UNUSABLE_RESPONSE');
  assert.equal(await page.getByTestId('history-owner-revalidation-required').count(),0);
  const composer=page.getByTestId('history-question');
  const send=page.getByRole('button',{name:'ارسال پرسش'});
  assert.equal(await composer.isEnabled(),true);
  assert.equal(await page.locator('html').getAttribute('lang'), 'fa');
  assert.equal(await page.locator('html').getAttribute('dir'), 'rtl');
  await page.keyboard.press('Tab');
  assert.equal(await page.locator('.history-skip').evaluate(el => el === document.activeElement), true);
  await page.keyboard.press('Enter');
  assert.equal(new URL(page.url()).hash, '#product-main');
  assert.equal(await page.locator('#product-main').evaluate(el => el === document.activeElement), true);
  const disclosure = page.getByRole('button', {name:'گفت‌وگوهای شما', exact:true});
  const loadMore = page.getByRole('button', {name:'نمایش گفت‌وگوهای بیشتر'});
  assert.equal(await disclosure.getAttribute('aria-expanded'), 'true');
  await loadMore.waitFor();
  await disclosure.click();
  assert.equal(await disclosure.getAttribute('aria-expanded'), 'false');
  await loadMore.waitFor({state:'hidden'});
  await second.waitFor({state:'hidden'});
  await disclosure.click();
  assert.equal(await disclosure.getAttribute('aria-expanded'), 'true');
  await loadMore.waitFor();
  await first.click({button:'right'});
  assert.equal(await page.getByRole('menu', {name:'گزینه‌های گفت‌وگو'}).count(), 0);
  await second.click();
  await composer.focus();
  assert.equal(await composer.evaluate(el=>getComputedStyle(el).outlineStyle),'none');
  await log.getByText(/پیام گفت‌وگوی دوم/).waitFor();
  assert.equal(await second.getAttribute('aria-current'), 'page');
  assert.equal(await page.getByRole('button', {name:'ارسال پرسش'}).isDisabled(), true);
  await composer.fill('پرسش آمادهٔ ارسال');
  assert.equal(await send.isEnabled(),true);
  await composer.fill('');
  const contrast = await second.evaluate(el => {
    const rgb = value => value.match(/[\d.]+/g).slice(0, 3).map(n => Number(n) / 255);
    const luminance = color => rgb(color).map(n => n <= 0.04045 ? n / 12.92 :
      ((n + 0.055) / 1.055) ** 2.4).reduce((sum, n, i) => sum + n * [0.2126, 0.7152, 0.0722][i], 0);
    const css = getComputedStyle(el);
    const pair = [luminance(css.color), luminance(css.backgroundColor)].sort((a,b) => a-b);
    return (pair[1] + 0.05) / (pair[0] + 0.05);
  });
  assert.ok(contrast >= 4.5, 'selected conversation contrast');
  await page.goBack();
  assert.equal(new URL(page.url()).hash, '');
  assert.equal(await second.getAttribute('aria-current'), 'page');
  console.log(engine + ' desktop: RTL, skip link, selected History after Back, disabled Send, contrast ' + contrast.toFixed(2));

  availability = 'offline';
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await page.getByTestId('chat-connection-warning').waitFor();
  await log.getByText(/پیام گفت‌وگوی دوم/).waitFor({state:'visible'});
  availability = 'ready';
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await page.getByTestId('chat-connection-warning').waitFor({state:'hidden'});
  await log.getByText(/پیام گفت‌وگوی دوم/).waitFor();
  assert.equal(await second.getAttribute('aria-current'), 'page');
  assert.equal(await page.locator('.history-error[role=alert]').count(), 0, 'clear the failed History refresh alert after recovery');
  console.log(engine + ' History: outage keeps messages and GET-only recovery clears the warning');

  const warning=page.getByTestId('chat-connection-warning');
  threadOffline=true;
  await first.click();
  await second.click();
  await warning.waitFor();
  for(const viewport of [{width:1280,height:800},{width:390,height:844}]){
    await page.setViewportSize(viewport);
    const pane=page.locator('.history-message-pane');
    await pane.evaluate(el=>{el.scrollTop=0;});
    for(const edge of [0,1]){
      const box=await warning.boundingBox();
      const clip=await pane.boundingBox();
      assert.ok(box.y+box.height<=clip.y+1,'warning and scrolling pane must not overlap');
      await pane.evaluate((el,end)=>{el.scrollTop=end?el.scrollHeight:0;},edge===0);
    }
    assert.ok(await pane.evaluate(el=>el.scrollHeight>el.clientHeight));
  }
  threadOffline=false;
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await warning.waitFor({state:'hidden'});
  await page.setViewportSize({width:390,height:844});
  const trigger = page.getByRole('button', {name:'بازکردن فهرست گفت‌وگوها'});
  await trigger.click();
  const drawer = page.locator('#product-chat-sidebar');
  await drawer.waitFor({state:'visible'});
  await page.keyboard.press('Escape');
  assert.equal(await drawer.isVisible(), true);
  await drawer.getByTestId('conversation-'+ids[1]).click();
  await drawer.waitFor({state:'hidden'});
  assert.equal(await page.locator('.history-main').evaluate(el => el.inert), false);
  await trigger.click();
  await drawer.waitFor({state:'visible'});
  await drawer.getByRole('button', {name:'بستن فهرست',exact:true}).click();
  await drawer.waitFor({state:'hidden'});
  assert.equal(await trigger.getAttribute('aria-expanded'), 'false');
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2));

  assert.equal(writes, 0);
  await composer.fill('پرسش آزمایشی');
  await send.click();
  const stop=page.getByTestId('history-stop');
  await stop.waitFor();
  await page.getByRole('status').filter({hasText:'در حال بررسی سؤال'}).waitFor();
  await stop.click();
  await page.getByText('ارسال توسط شما متوقف شد.',{exact:true}).waitFor();
  await page.waitForFunction(()=>document.activeElement?.id==='product-question');
  finishSend?.();
  assert.equal(await stop.count(),0);
  assert.equal(writes, 1);
  const settleFromHistory=async(id,question,result)=>{
    acceptedSend={id,question,result};
    historyReady=false;
    await composer.fill(question);
    const unavailableStatus=page.waitForResponse(response=>
      response.url().includes('/message-requests/status?')&&response.status()===503);
    await send.click();
    await unavailableStatus;
    assert.equal(await page.getByTestId('response-timer').count(),0);
    historyReady=true;
    await log.getByText(question,{exact:true}).waitFor();
    await page.locator('[role=status][aria-atomic=true][dir=rtl]').waitFor({state:'hidden'});
    await stop.waitFor({state:'hidden'});
    await page.waitForFunction(()=>JSON.parse(
      sessionStorage.getItem('rag-finance-attempt-correlation-v1')??'[]').length===0);
  };
  const markdown=[
    'پاسخ مستند تاریخچه','', '### مقایسه', '',
    'گزینه | معیار','--- | --- |','خرید | مبلغ اولیه','| اجاره | مبلغ ماهانه |','',
    '1. **گام اول**','2. **گام دوم**','',
    '> **نکتهٔ کلیدی:** متن نکته','',
    '> **تلنگر:** پیش از تصمیم مکث کنید','',
    '> **هشدار ریسک:** متن هشدار','',
    '> مثال واقعی: متن مثال','',
    '```formula','ثروت خالص = دارایی‌ها − بدهی‌ها','```','',
    'درآمد خالص = درآمد ناخالص − کسورات','',
    'درآمد ناخالص ← کسر بیمه و مالیات ← درآمد خالص','',
    '```chart','{"title":"سهم مسکن","unit":"%","items":[{"label":"مسکن","value":40},{"label":"پس‌انداز","value":30},{"label":"سرمایه‌گذاری","value":20},{"label":"هدیه","value":10}]}','```','',
    '```chart','{"title":"RAW_INVALID_CHART_JSON","unit":"%","items":[{"label":"مسکن","value":-1}]}','```','',
    'عدد ماهانه را می‌گویید؟',
  ].join('\n');
  await settleFromHistory('msg_history_ready','پرسش آماده در تاریخچه',{
    state:'READY',outcome:'ANSWER',answer_markdown:markdown,
    claims:[{text:'پاسخ مستند تاریخچه',quote:'شاهد پاسخ',chunk_id:'chunk_1'}],
  });
  const rich=log.locator('.answer-markdown').filter({hasText:'پاسخ مستند تاریخچه'});
  await rich.getByText('پاسخ مستند تاریخچه',{exact:true}).waitFor();
  assert.ok(await log.getByRole('button',{name:'کپی پیام'}).count()>=2);
  assert.equal(await rich.locator('h3').textContent(),'مقایسه');
  assert.equal(await rich.locator('th').count(),2);
  assert.deepEqual(await rich.locator('tbody td').allTextContents(),
    ['خرید','مبلغ اولیه','اجاره','مبلغ ماهانه']);
  assert.deepEqual(await rich.locator('ol.answer-markdown-stepper li > span:last-child').allTextContents(),
    ['گام اول','گام دوم']);
  assert.deepEqual((await rich.locator('.answer-markdown-step-number').allTextContents()).map(s=>s.trim()),['۱','۲']);
  assert.match(await rich.locator('.answer-markdown-note--tip').textContent(),/نکتهٔ کلیدی/);
  const nudge=rich.locator('.answer-markdown-note--nudge');
  assert.match(await nudge.textContent(),/تلنگر/);
  assert.equal(await nudge.locator('.answer-markdown-alert').count(),0);
  assert.equal(await nudge.locator('.answer-markdown-nudge-icon').getAttribute('aria-hidden'),'true');
  assert.match(await rich.locator('.answer-markdown-note--warning .answer-markdown-alert').textContent(),/⚠/);
  assert.match(await rich.locator('.answer-markdown-note--example').textContent(),/مثال واقعی/);
  assert.deepEqual(await rich.locator('.answer-markdown-formula').allTextContents(),
    ['ثروت خالص = دارایی‌ها − بدهی‌ها','درآمد خالص = درآمد ناخالص − کسورات']);
  assert.ok(await rich.locator('.answer-markdown-formula').first().evaluate(formula=>{
    const text=formula.firstChild;
    const position=term=>{
      const start=text.textContent.indexOf(term);
      const range=document.createRange();
      range.setStart(text,start);
      range.setEnd(text,start+term.length);
      return range.getBoundingClientRect().left;
    };
    return position('دارایی‌ها')>position('−')&&position('−')>position('بدهی‌ها');
  }), 'the asset operand precedes subtraction and liabilities in RTL reading order');
  assert.deepEqual(await rich.locator('.answer-markdown-flow-chip').allTextContents(),
    ['درآمد ناخالص','کسر بیمه و مالیات','درآمد خالص']);
  assert.equal(await rich.locator('.answer-markdown-chart > summary').textContent(),'سهم مسکن');
  const values=await rich.locator('.answer-chart-value').allTextContents();
  assert.deepEqual(values.map(value=>value.match(/[۰-۹]+/u)?.[0]),['۴۰','۳۰','۲۰','۱۰']);
  assert.equal(await rich.getByText(/RAW_INVALID_CHART_JSON/).count(),0);
  assert.equal(await rich.locator('p').last().textContent(),'عدد ماهانه را می‌گویید؟');
  for(const viewport of [{width:1280,height:800},{width:390,height:844}]){
    await page.setViewportSize(viewport);
    assert.ok(await rich.evaluate(el=>{
      const table=el.querySelector('.answer-markdown-table').getBoundingClientRect();
      const quote=el.querySelector('.answer-markdown-note').getBoundingClientRect();
      const chart=el.querySelector('.answer-markdown-chart').getBoundingClientRect();
      const column=[...el.querySelectorAll('th:first-child,td:first-child')].map(cell=>getComputedStyle(cell));
      return column.every(style=>style.minWidth==='96px'&&style.whiteSpace==='nowrap'&&style.wordBreak==='normal')&&
        table.bottom<=quote.top&&quote.bottom<=chart.top&&getComputedStyle(el).direction==='rtl'&&
        getComputedStyle(el.querySelector('.answer-markdown-flow')).flexWrap==='wrap'&&
        getComputedStyle(el.querySelector('.answer-markdown-formula')).textAlign==='center'&&
        getComputedStyle(el.querySelector('.answer-markdown-formula')).direction==='rtl'&&
        getComputedStyle(el.querySelector('.answer-markdown-formula')).unicodeBidi==='isolate'&&
        getComputedStyle(el.querySelector('.answer-markdown-note--warning')).backgroundColor!==
          getComputedStyle(el.querySelector('.answer-markdown-note--example')).backgroundColor&&
        document.documentElement.scrollWidth<=innerWidth+2;
    }));
  }
  const quoteDisclosure=log.getByText('مشاهده منابع و نقل‌قول‌ها',{exact:true});
  if(expectDuration)await log.getByTestId('response-duration').waitFor();
  else assert.equal(await log.getByTestId('response-duration').count(),0);
  if(expectCitations){
    await quoteDisclosure.click();
    await log.getByText('شاهد پاسخ',{exact:true}).waitFor();
    await page.keyboard.press('Escape');
    await log.getByText('شاهد پاسخ',{exact:true}).waitFor({state:'hidden'});
  }else{
    assert.equal(await quoteDisclosure.count(),0);
  }
  await settleFromHistory('msg_history_no_answer','پیگیری بدون شاهد',{
    state:'READY',outcome:'NO_ANSWER',claims:[],
  });
  const noAnswer=log.getByTestId('live-no-answer');
  await noAnswer.waitFor();
  assert.equal(await noAnswer.getAttribute('data-error-code'),'NOT_IN_SOURCES');
  assert.match(await noAnswer.textContent(),/^برای این پرسش در منابع فعلی پاسخ مستندی پیدا نشد/);
  await composer.fill('پرسش بعدی آماده است');
  assert.equal(await send.isEnabled(),true);
  assert.equal(writes,3,'History recovery issued no duplicate POST');
  await context.setOffline(true);
  await send.click();
  const offline=page.locator('[data-error-code="NETWORK_OFFLINE"]');
  await offline.waitFor();
  assert.match(await offline.textContent(),/اتصال به سرور برقرار نیست/);
  assert.equal(writes,3,'A known offline send must avoid posting');
  await context.setOffline(false);
  engineBusy=true;
  await send.click();
  await page.getByText('سامانه در حال حاضر شلوغ است؛ لطفاً چند دقیقهٔ دیگر دوباره تلاش کنید.').waitFor();
  assert.doesNotMatch(await page.locator('.history-error').textContent(),/۵ ثانیه/);
  assert.equal(await page.locator('.history-error').getAttribute('data-error-code'),'TEMPORARY_UNAVAILABLE');
  engineBusy=false;
  assert.equal(await log.getByRole('button',{name:'تلاش مجدد',exact:true}).count(),0);
  const retryQuestion=('متن آزمایشی برای بررسی اسکرول. ').repeat(18).trim();
  expectedRetry='msg_scroll_fixture_9';
  acceptedSend={id:expectedRetry,question:retryQuestion,result:{
    state:'READY',outcome:'ANSWER',claims:[{text:'پاسخ پس از تلاش مجدد',quote:'شاهد',chunk_id:'chunk_1'}],
  }};
  historyReady=false;
  await page.reload();
  const draft='پرسش بعدی آماده است';
  await composer.fill(draft);
  assert.equal(await composer.inputValue(),draft);
  await log.getByRole('button',{name:'تلاش مجدد',exact:true}).click();
  await page.getByRole('status').filter({hasText:'در حال بررسی سؤال'}).waitFor();
  assert.equal(await composer.inputValue(),draft);
  assert.equal(await log.getByTestId('history-message-'+expectedRetry).count(),1);
  historyReady=true;
  await log.getByText('پاسخ پس از تلاش مجدد',{exact:true}).waitFor();
  assert.equal(await log.getByTestId('history-message-'+expectedRetry).count(),1);
  assert.equal(await log.getByRole('button',{name:'تلاش مجدد',exact:true}).count(),0);
  assert.equal(new URL(page.url()).searchParams.get('chat'),ids[1]);
  detailSidebar=true;
  await page.reload();
  await log.getByText('پاسخ پس از تلاش مجدد',{exact:true}).waitFor();
  await page.getByRole('heading',{name:'۱۳',exact:true}).waitFor();
  const questionBubble=log.getByTestId('history-message-'+expectedRetry);
  const answerBubble=log.getByTestId('arvan-live-result');
  for(const bubble of [questionBubble,answerBubble]){
    const copy=bubble.locator('xpath=following-sibling::button');
    assert.equal(await bubble.locator('.message-copy').count(),0);
    const bubbleBox=await bubble.boundingBox(), copyBox=await copy.boundingBox();
    assert.ok(copyBox.y>=bubbleBox.y+bubbleBox.height-1);
    assert.ok(copyBox.width>=28&&copyBox.height>=28);
  }
  availability = 'revoked';
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await page.getByTestId('history-login-required').waitFor();
  assert.equal(await log.getByText(/پیام گفت‌وگوی دوم/).count(), 0);
  assert.equal(writes, 5);
  console.log(engine + ' revoked: History purged after 401 without another write');
  if(process.env.HISTORY_BROWSER_FOLDER_FIXTURE){
    await context.addCookies([{name:'__Host-rag-session',value:'a'.repeat(43),url:base.origin.replace('http:','https:'),secure:true}]);
    const folderPage=await context.newPage();
    folderPage.setDefaultTimeout(10000);
    const folder='1'.repeat(32),destination='2'.repeat(32);
    let activeFolder=folder,created=false,rejectCreate=true;
    const owner=fixture('valid_conversation').owner_user_id;
    await folderPage.route('**/history?chat=*',route=>route.continue({headers:{
      ...route.request().headers(),'x-auth-ci-proxy-proof':process.env.HISTORY_BROWSER_FOLDER_FIXTURE,
    }}));
    await folderPage.route('**/api/product-capabilities',route=>route.fulfill({json:{
      kind:'ui_runtime_capabilities',contract_version:'ui.runtime_capabilities.v2',
      send_mode:'LIVE_DISPATCH',engine_available:true,generation_available:true,
    }}));
    await folderPage.route('**/api/history/**',route=>{
      const req=route.request(),url=new URL(req.url()),path=url.pathname;
      if(path.endsWith('/daily-quota'))return route.fulfill({json:{limit:100,remaining:99}});
      if(path.endsWith('/folders'))return route.fulfill({json:{owner_user_id:owner,items:[
        {id:folder,name:'طراحی پرامپت',active_count:1},{id:destination,name:'پوشهٔ مقصد',active_count:0},
      ]}});
      if(path.endsWith('/sidebar')){
        activeFolder=req.postDataJSON().value;
        return route.fulfill({json:{updated:true}});
      }
      if(path.endsWith('/conversations')&&req.method()==='POST'){
        assert.equal(url.searchParams.get('folder'),destination);
        assert.ok(req.headers()['x-csrf-token']);
        if(rejectCreate)return route.fulfill({status:503});
        created=true;
        const request=req.postDataJSON();
        const receipt=fixture('valid_history_create_receipt');
        return route.fulfill({status:201,json:{...receipt,client_conversation_id:request.client_conversation_id,
          idempotency_key:request.idempotency_key,conversation:{...fixture('valid_conversation'),
            conversation_id:'created-in-folder',title:null}}});
      }
      if(path.endsWith('/conversations')){
        const doc=fixture('valid_paginated_conversations');
        doc.items=[];
        if(url.searchParams.get('folder')==='-')doc.items.push({...fixture('valid_conversation'),
          conversation_id:ids[1],title:'گفت‌وگوی دیگر'});
        if(created&&url.searchParams.get('folder')===destination)doc.items.push({...fixture('valid_conversation'),
          conversation_id:'created-in-folder',title:null});
        doc.page={limit:20,has_more:false,next_cursor:null};
        return route.fulfill({json:doc});
      }
      const id=path.split('/').at(-2);
      const doc=fixture('valid_history_messages_page');
      const items=id==='created-in-folder'?[{...fixture('valid_user_message'),conversation_id:id,text:'سلام'}]:[];
      return route.fulfill({json:{...doc,conversation_id:id,items,answers:[],
        page:{limit:30,has_more:false,next_cursor:null},conversation_sidebar:{
          title:id===ids[0]?'۱۳':null,folder_id:id===ids[0]?activeFolder:id==='created-in-folder'?destination:null,pinned_at:null,
        }}});
    });
    await folderPage.goto(new URL('/history?chat='+ids[0],base).href);
    const original=folderPage.locator('#folder-'+folder).getByTestId('conversation-'+ids[0]);
    await original.waitFor();
    assert.equal(await original.getAttribute('aria-current'),'page');
    await folderPage.getByRole('heading',{name:'۱۳',exact:true}).waitFor();
    await folderPage.getByRole('button',{name:'گزینه‌های ۱۳',exact:true}).click();
    await folderPage.getByRole('menuitem',{name:'انتقال به پوشه'}).click();
    await folderPage.getByRole('combobox',{name:'پوشهٔ مقصد'}).selectOption(destination);
    await folderPage.getByRole('button',{name:'انتقال',exact:true}).click();
    const moved=folderPage.locator('#folder-'+destination).getByTestId('conversation-'+ids[0]);
    await moved.waitFor();
    assert.equal(await moved.getAttribute('aria-current'),'page');
    const trigger=folderPage.getByRole('button',{name:'گزینه‌های پوشهٔ پوشهٔ مقصد'});
    async function createInFolder(){
      await trigger.click();
      await folderPage.getByRole('menuitem',{name:'گفت‌وگوی جدید',exact:true}).click();
    }
    assert.equal(await folderPage.getByRole('button',{name:'گفت‌وگوی جدید در پوشهٔ پوشهٔ مقصد'}).count(),0);
    await createInFolder();
    const error=folderPage.getByText('ایجاد گفت‌وگو در پوشه کامل نشد.',{exact:true});
    await error.waitFor();
    await folderPage.getByTestId('conversation-'+ids[1]).click();
    await error.waitFor({state:'hidden'});
    rejectCreate=false;
    const folderToggle=folderPage.locator('[aria-controls="folder-'+destination+'"]');
    await folderToggle.click();
    assert.equal(await folderToggle.getAttribute('aria-expanded'),'false');
    await createInFolder();
    const newRow=folderPage.locator('#folder-'+destination).getByTestId('conversation-created-in-folder');
    await newRow.waitFor();
    assert.equal(await newRow.getAttribute('aria-current'),'page');
    await folderPage.setViewportSize({width:320,height:780});
    await folderPage.getByRole('button',{name:'بازکردن فهرست گفت‌وگوها',exact:true}).filter({visible:true}).click();
    const sidebar=folderPage.locator('.history-sidebar-scroll');
    assert.ok(await sidebar.evaluate(el=>el.scrollWidth===el.clientWidth));
    const sidebarBox=await sidebar.boundingBox(), triggerBox=await trigger.boundingBox();
    assert.ok(triggerBox.x>=sidebarBox.x&&triggerBox.x+triggerBox.width<=sidebarBox.x+sidebarBox.width);
    const short=folderPage.getByText('سلام',{exact:true});
    await short.waitFor();
    assert.deepEqual(await short.evaluate(el=>{
      const range=document.createRange();
      range.selectNodeContents(el);
      const style=getComputedStyle(el);
      return [range.getClientRects().length,style.wordBreak,style.overflowWrap];
    }),[1,'normal','break-word']);
    console.log(engine+' folder menu, narrow sidebar, refresh and move: passed');
  }
} finally {
  await context.close();
  await browser.close();
}
