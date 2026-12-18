import test from 'node:test';
import assert from 'node:assert/strict';
import {billingApi,supportApi,supportBodyFits,requestChatJson,HistoryFailure,failureLabel,historyErrorCode} from '../../../apps/web/src/history/client.ts';
import {coachOperation,forwardHistoryProxy} from '../../../apps/web/src/history/proxy.ts';
import {validSupportQuery} from '../../../apps/web/src/auth/server/product-session.ts';

const id='68a281f8-6dee-4f4a-9b82-ae6cbf1281a1';
const key='48a281f8-6dee-4f4a-9b82-ae6cbf1281a1';
const base={code:'basic',title:'پایه محدود',tier:0,question_limit:20,token_limit:30000,modules:['chat'],price_toman:0};
const education={code:'education',title:'آموزشی',tier:1,question_limit:100,token_limit:150000,modules:['chat','learning'],price_toman:100000};
const usage=plan=>({plan,questions:3,tokens:120,period_start:'2026-12-01',period_end:'2027-01-01',subscription:null});

test('billing client uses signed paths, idempotency key and Sandbox callback without replacing usage history',async t=>{
  const requests=[];
  let active=base;
  const order={id,request_key:key,plan_code:'education',amount_toman:100000,mode:'sandbox',status:'pending',authority:'sandbox-token',checkout_url:null};
  t.mock.method(globalThis,'fetch',async(url,init)=>{
    requests.push({url,...init});
    if(url.endsWith('/plans'))return Response.json([base,education]);
    if(url.endsWith('/usage'))return Response.json(usage(active));
    if(url.endsWith('/callback')){active=education;return Response.json({...order,status:'verified'});}
    if(url.endsWith('/payments')&&init.method==='GET')return Response.json([order]);
    if(url.includes('/admin/billing/plans/'))return Response.json({...education,question_limit:120});
    return Response.json(order,{status:201});
  });
  const csrf='csrf-test';
  assert.equal((await billingApi.plans()).length,2);
  assert.equal((await billingApi.usage()).plan.code,'basic');
  const pending=await billingApi.start(csrf,'education',key);
  assert.equal(pending.mode,'sandbox');
  assert.equal((await billingApi.orders())[0].id,id);
  const verified=await billingApi.callback(csrf,pending);
  assert.equal(verified.status,'verified');
  assert.deepEqual(await billingApi.usage(),usage(education));
  await billingApi.updatePlan(csrf,'education',{question_limit:120});
  assert.deepEqual(requests.map(({method,url})=>[method,url]),[
    ['GET','/api/history/billing/plans'],['GET','/api/history/billing/usage'],
    ['POST','/api/history/billing/payments'],['GET','/api/history/billing/payments'],
    ['POST','/api/history/billing/payments/'+id+'/callback'],['GET','/api/history/billing/usage'],
    ['PATCH','/api/history/admin/billing/plans/education'],
  ]);
  assert.deepEqual(JSON.parse(requests[2].body),{plan_code:'education',request_key:key});
  assert.deepEqual(JSON.parse(requests[4].body),{authority:'sandbox-token',outcome:'verified'});
  assert.ok(requests.filter(r=>r.method!=='GET').every(r=>r.headers['X-CSRF-Token']===csrf&&r.credentials==='same-origin'));
});

test('support client tracks owner/admin ticket routes, status and byte ceiling',async t=>{
  const fields={subject:'پرداخت',category:'billing',message:'لطفاً بررسی شود.'};
  const requests=[];
  t.mock.method(globalThis,'fetch',async(url,init)=>{
    requests.push({url,...init});
    return Response.json({id,...fields,status:'resolved',response:'پاسخ'});
  });
  const csrf='csrf-test';
  await supportApi.create(csrf,fields);
  await supportApi.list(false,{status:'open',offset:100});
  await supportApi.detail(id);
  await supportApi.edit(csrf,id,fields);
  await supportApi.list(true,{status:'in_progress'});
  await supportApi.respond(csrf,id,{status:'resolved',response:'پاسخ'});
  assert.deepEqual(requests.map(({method,url})=>[method,url]),[
    ['POST','/api/history/support/tickets'],['GET','/api/history/support/tickets?status=open&offset=100'],
    ['GET','/api/history/support/tickets/'+id],['PATCH','/api/history/support/tickets/'+id],
    ['GET','/api/history/admin/support/tickets?status=in_progress'],
    ['POST','/api/history/admin/support/tickets/'+id+'/response'],
  ]);
  assert.equal(supportBodyFits(fields),true);
  assert.equal(supportBodyFits({...fields,message:'آ'.repeat(5000)}),false);
  await assert.rejects(supportApi.create(csrf,{...fields,message:'آ'.repeat(5000)}),error=>error.status===413);
  assert.equal(requests.length,6);
  assert.deepEqual(JSON.parse(requests[5].body),{status:'resolved',response:'پاسخ'});
});

test('monthly plan limit maintains the P5 quota error and Persian message',async t=>{
  t.mock.method(globalThis,'fetch',async()=>Response.json({code:'PLAN_QUOTA_EXCEEDED',usage:usage(base)},{status:429}));
  await assert.rejects(requestChatJson('/api/history/messages',{method:'POST'},1000),error=>{
    assert.ok(error instanceof HistoryFailure);
    assert.equal(error.reason,'quota');
    assert.equal(error.monthlyUsage.plan.code,'basic');
    assert.equal(historyErrorCode(error),'QUOTA_OR_SESSION_EXPIRED');
    assert.match(failureLabel(error),/سقف مصرف ماهانه/);
    return true;
  });
});

test('billing/support proxy allows only exact valid routes and list filters without unsigned fallback',async t=>{
  const routes=[
    ['GET',['billing','plans'],'billing-plans'],['GET',['billing','usage'],'billing-usage'],
    ['GET',['billing','payments'],'billing-orders'],['POST',['billing','payments'],'billing-start'],
    ['POST',['billing','payments',id,'callback'],'billing-callback'],
    ['PATCH',['admin','billing','plans','education'],'billing-plan-update'],
    ['GET',['support','tickets'],'support-list'],['POST',['support','tickets'],'support-create'],
    ['GET',['support','tickets',id],'support-detail'],['PATCH',['support','tickets',id],'support-edit'],
    ['GET',['admin','support','tickets'],'support-admin-list'],
    ['POST',['admin','support','tickets',id,'response'],'support-respond'],
  ];
  for(const [method,path,op] of routes)assert.equal(coachOperation(path,method),op);
  assert.equal(coachOperation(['billing','payments','bad-id','callback'],'POST'),undefined);
  assert.equal(coachOperation(['admin','billing','plans','unknown'],'PATCH'),undefined);
  assert.equal(coachOperation(['support','tickets',id],'DELETE'),undefined);
  assert.equal(coachOperation(['admin','support','tickets',id,'response'],'GET'),undefined);
  for(const query of ['status=open&offset=100','status=resolved','offset=0'])assert.equal(validSupportQuery(new URLSearchParams(query)),true);
  for(const query of ['status=open&status=resolved','status=unknown','offset=-1','offset=100001','owner_id=other'])
    assert.equal(validSupportQuery(new URLSearchParams(query)),false);
  const upstream=t.mock.method(globalThis,'fetch',async()=>{throw new Error('unsigned forwarding');});
  for(const [method,path] of routes){
    const reply=await forwardHistoryProxy(new Request('http://localhost/api/history/'+path.join('/'),{method}),path);
    assert.ok([401,403,404,503].includes(reply.status));
  }
  assert.equal(upstream.mock.callCount(),0);
});

test('billing and support cards display actual limits, Persian prices and safe ticket responses',async()=>{
  const {createRequire}=await import('node:module');
  const {readFileSync,existsSync}=await import('node:fs');
  const {resolve,dirname}=await import('node:path');
  const {fileURLToPath}=await import('node:url');
  const web=fileURLToPath(new URL('../../../apps/web/',import.meta.url));
  const require=createRequire(web+'package.json');
  const {transpileModule,ModuleKind,JsxEmit}=require('typescript');
  const {createElement}=require('react');
  const {renderToStaticMarkup}=require('react-dom/server');
  const client=await import('../../../apps/web/src/history/client.ts');
  const modules=new Map();
  function load(file){
    if(modules.has(file))return modules.get(file);
    const exports={};modules.set(file,exports);
    const {outputText}=transpileModule(readFileSync(file,'utf8'),{compilerOptions:{module:ModuleKind.CommonJS,jsx:JsxEmit.ReactJSX}});
    const localRequire=specifier=>{
      if(!specifier.startsWith('.'))return require(specifier);
      const path=resolve(dirname(file),specifier);
      if(path===web+'src/history/client')return client;
      for(const extension of ['.tsx','.ts',''])if(existsSync(path+extension))return load(path+extension);
      throw new Error('Missing component import: '+specifier);
    };
    new Function('require','exports',outputText)(localRequire,exports);
    return exports;
  }
  const {BillingPlanCard,BillingUsageCard}=load(web+'src/ui/billing-panel.tsx');
  const {SupportTicketCard}=load(web+'src/ui/support-panel.tsx');
  const render=(component,props)=>renderToStaticMarkup(createElement(component,props));
  const card=render(BillingUsageCard,{usage:{...usage(base),questions:25}});
  assert.match(card,/۲۵ از ۲۰/);
  assert.match(card,/توکن/);
  assert.match(card,/۰ باقی‌مانده/);
  const upgrade=render(BillingPlanCard,{plan:education,activeTier:0,busy:false,onUpgrade(){}});
  assert.match(upgrade,/۱۰۰٬۰۰۰ تومان/);
  assert.match(upgrade,/ارتقای پلن/);
  assert.doesNotMatch(render(BillingPlanCard,{plan:base,activeTier:0,busy:false,onUpgrade(){}}),/ارتقای پلن/);
  const ticket={id,owner_id:'private-owner',subject:'پیام',category:'billing',status:'resolved',
    message:'<script>test</script>',response:'پاسخ متخصص',created_at:'2026-12-18T12:00:00Z'};
  const owner=render(SupportTicketCard,{ticket,admin:false});
  assert.match(owner,/حل‌شده/);
  assert.match(owner,/پاسخ متخصص/);
  assert.match(owner,/&lt;script&gt;/);
  assert.doesNotMatch(owner,/private-owner|<script>/);
  assert.match(render(SupportTicketCard,{ticket,admin:true,onReply(){}}),/پاسخ و تغییر وضعیت/);
});

test('existing catch-all Next route and local preview expose billing and support',async()=>{
  const {GET,PATCH}=await import('../../../apps/web/app/api/history/[...path]/route.ts');
  for(const [handler,method,path] of [[GET,'GET',['billing','usage']],[PATCH,'PATCH',['admin','billing','plans','basic']]]){
    const reply=await handler(new Request('http://localhost/api/history/'+path.join('/'),{method}),{params:Promise.resolve({path})});
    assert.ok([401,403,404,503].includes(reply.status));
  }
  const {readFileSync}=await import('node:fs');
  const preview=readFileSync(new URL('../../../infra/phase4/preview.py',import.meta.url),'utf8');
  assert.match(preview,/build_documents_router, build_enrichment_router, build_billing_router, build_support_router\):/);
  const original={DEPLOY_MODE:process.env.DEPLOY_MODE,P4_LOCAL_MAC_PREVIEW:process.env.P4_LOCAL_MAC_PREVIEW,
    P4_LOCAL_PREVIEW_API_PORT:process.env.P4_LOCAL_PREVIEW_API_PORT};
  try{
    process.env.DEPLOY_MODE='ip_test';process.env.P4_LOCAL_MAC_PREVIEW='1';process.env.P4_LOCAL_PREVIEW_API_PORT='8080';
    const {default:config}=await import('../../../apps/web/next.config.ts?billing-preview');
    assert.ok((await config.rewrites()).beforeFiles.some(rule=>rule.source==='/api/history/:path*'&&rule.destination==='http://127.0.0.1:8080/v1/:path*'));
  }finally{
    for(const [name,value] of Object.entries(original)){
      if(value===undefined)delete process.env[name];else process.env[name]=value;
    }
  }
});
