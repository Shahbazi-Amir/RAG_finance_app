import test from 'node:test';
import assert from 'node:assert/strict';
import {enrichmentApi,enrichmentGateByStatus,enrichmentCreditLabels} from '../../../apps/web/src/history/client.ts';
import {coachOperation,forwardHistoryProxy} from '../../../apps/web/src/history/proxy.ts';
import {validQaBankQuery} from '../../../apps/web/src/auth/server/product-session.ts';

const id='68a281f8-6dee-4f4a-9b82-ae6cbf1281a1';

test('enrichment client sends signed proxy paths, write bodies and Persian search pagination',async t=>{
  const requests=[];
  t.mock.method(globalThis,'fetch',async(url,init)=>{
    requests.push({url,...init});
    return Response.json({});
  });
  const csrf='csrf-test',fields={question:'بودجه چیست؟',content:'پاسخ',source_title:'منبع',credit_role:'direct_author'};
  await enrichmentApi.queue();
  await enrichmentApi.drafts();
  await enrichmentApi.setQueueStatus(csrf,id,'handled');
  await enrichmentApi.create(csrf,{...fields,kind:'approved_answer',queue_id:id});
  await enrichmentApi.create(csrf,{...fields,kind:'new_source',credit_role:'editorial_supervision'});
  await enrichmentApi.edit(csrf,id,fields);
  await enrichmentApi.generate(csrf,fields.question);
  for(const action of Object.values(enrichmentGateByStatus))await enrichmentApi.gate(csrf,id,action);
  await enrichmentApi.exportPackage(id);
  await enrichmentApi.bank('بودجه خانوار',21,20);
  assert.deepEqual(requests.map(({method,url})=>[method,url]),[
    ['GET','/api/history/enrichment/queue'],['GET','/api/history/enrichment/drafts'],
    ['PATCH','/api/history/enrichment/queue/'+id],['POST','/api/history/enrichment/drafts'],
    ['POST','/api/history/enrichment/drafts'],['PATCH','/api/history/enrichment/drafts/'+id],
    ['POST','/api/history/enrichment/generate'],
    ...['review','approve','publish','rollback'].map(action=>['POST','/api/history/enrichment/drafts/'+id+'/'+action]),
    ['GET','/api/history/enrichment/drafts/'+id+'/export'],
    ['GET','/api/history/qa-bank?'+new URLSearchParams({q:'بودجه خانوار',limit:'21',offset:'20'})],
  ]);
  assert.ok(requests.filter(r=>r.method!=='GET').every(r=>r.credentials==='same-origin'&&r.headers['X-CSRF-Token']===csrf));
  assert.deepEqual(JSON.parse(requests[3].body),{...fields,kind:'approved_answer',queue_id:id});
  assert.equal(JSON.parse(requests[4].body).credit_role,'editorial_supervision');
  assert.deepEqual(JSON.parse(requests[7].body),{});
  assert.deepEqual(Object.values(enrichmentGateByStatus),['review','approve','publish','rollback']);
  assert.notEqual(enrichmentCreditLabels.direct_author,enrichmentCreditLabels.editorial_supervision);
});

test('enrichment proxy accepts exact allowed methods and UUIDs and validates public search',()=>{
  const routes=[
    ['GET',['enrichment','queue'],'enrichment-queue'],
    ['PATCH',['enrichment','queue',id],'enrichment-queue-status'],
    ['POST',['enrichment','drafts'],'enrichment-create'],
    ['PATCH',['enrichment','drafts',id],'enrichment-edit'],
    ['POST',['enrichment','generate'],'enrichment-generate'],
    ...['review','approve','publish','rollback'].map(action=>['POST',['enrichment','drafts',id,action],'enrichment-'+action]),
    ['GET',['enrichment','drafts',id,'export'],'enrichment-export'],
    ['GET',['qa-bank'],'qa-bank'],
  ];
  for(const [method,path,operation] of routes)assert.equal(coachOperation(path,method),operation);
  assert.equal(coachOperation(['enrichment','drafts','bad','publish'],'POST'),undefined);
  assert.equal(coachOperation(['enrichment','drafts',id,'publish'],'GET'),undefined);
  assert.equal(coachOperation(['qa-bank'],'POST'),undefined);
  for(const query of ['q=بودجه&limit=21&offset=0','q=','limit=100&offset=100000'])
    assert.equal(validQaBankQuery(new URLSearchParams(query)),true);
  for(const query of ['q=a&q=b','limit=101','offset=-1','offset=100001','owner_id=user','q='+ 'x'.repeat(201)])
    assert.equal(validQaBankQuery(new URLSearchParams(query)),false);
});

test('new routes never fall through to unsigned upstream',async t=>{
  const upstream=t.mock.method(globalThis,'fetch',async()=>{throw new Error('unsigned forwarding');});
  for(const [method,path] of [['GET',['qa-bank']],['GET',['enrichment','queue']],['POST',['enrichment','drafts',id,'publish']]]){
    const reply=await forwardHistoryProxy(new Request('http://localhost/api/history/'+path.join('/'),{method}),path);
    assert.ok([401,403,404,503].includes(reply.status));
  }
  assert.equal(upstream.mock.callCount(),0);
});

test('local preview rewrites enrichment to the isolated API router',async t=>{
  t.mock.method(globalThis,'fetch',async()=>{throw new Error('test must not access the network');});
  const original={DEPLOY_MODE:process.env.DEPLOY_MODE,P4_LOCAL_MAC_PREVIEW:process.env.P4_LOCAL_MAC_PREVIEW,
    P4_LOCAL_PREVIEW_API_PORT:process.env.P4_LOCAL_PREVIEW_API_PORT};
  try{
    process.env.DEPLOY_MODE='ip_test';
    process.env.P4_LOCAL_MAC_PREVIEW='1';
    process.env.P4_LOCAL_PREVIEW_API_PORT='8080';
    const {default:config}=await import('../../../apps/web/next.config.ts?enrichment-preview');
    const rewrites=await config.rewrites();
    assert.deepEqual(rewrites.beforeFiles[0],{source:'/api/history/enrichment/:path*',
      destination:'http://127.0.0.1:8080/v1/admin/enrichment/:path*'});
    assert.deepEqual(rewrites.beforeFiles[1],{source:'/api/history/:path*',
      destination:'http://127.0.0.1:8080/v1/:path*'});
    process.env.DEPLOY_MODE='production';
    const {default:production}=await import('../../../apps/web/next.config.ts?enrichment-production');
    assert.deepEqual(await production.rewrites(),[]);
  }finally{
    for(const [key,value] of Object.entries(original)){
      if(value===undefined)delete process.env[key];else process.env[key]=value;
    }
  }
});

test('draft cards display only the applicable gate action and the bank card renders text safely',async()=>{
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
    const exports={};
    modules.set(file,exports);
    const {outputText}=transpileModule(readFileSync(file,'utf8'),{
      compilerOptions:{module:ModuleKind.CommonJS,jsx:JsxEmit.ReactJSX},
    });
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
  const {EnrichmentDraftCard}=load(web+'src/ui/enrichment-panel.tsx');
  const {QaBankEntryCard}=load(web+'src/ui/qa-bank-panel.tsx');
  const item={id,question:'پرسش',content:'<script>private</script>',source_title:'منبع',
    credit_role:'direct_author',kind:'approved_answer',queue_id:null,revision:0};
  const render=status=>renderToStaticMarkup(createElement(EnrichmentDraftCard,{
    item:{...item,status},busy:false,onEdit(){},onGate(){},
  }));
  const draft=render('draft');
  assert.match(draft,/پیش‌نویس · قرنطینه/);
  assert.match(draft,/بازبینی/);
  assert.match(draft,/ویرایش/);
  assert.doesNotMatch(draft,/<script>|>انتشار<|>تأیید علمی</);
  assert.match(render('reviewed'),/>تأیید علمی</);
  assert.match(render('approved'),/>انتشار</);
  assert.match(render('published'),/>بازگشت از انتشار</);
  const bank=renderToStaticMarkup(createElement(QaBankEntryCard,{item:{...item,answer:item.content,
    credit_role:'editorial_supervision'}}));
  assert.match(bank,/سرپرستی ویراستاری/);
  assert.match(bank,/&lt;script&gt;/);
  assert.doesNotMatch(bank,/<script>|نویسندهٔ مستقیم/);
});
