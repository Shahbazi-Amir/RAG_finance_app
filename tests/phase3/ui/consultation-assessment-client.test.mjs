import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {consultationApi,consultationAudioFormat,assessmentHubApi} from '../../../apps/web/src/history/client.ts';
import {coachOperation,forwardHistoryProxy} from '../../../apps/web/src/history/proxy.ts';
import {validAssessmentHubQuery,signedDocumentBody} from '../../../apps/web/src/auth/server/product-session.ts';
import {boundedAudioBody,CONSULTATION_MAX_AUDIO} from '../../../apps/web/src/history/bounded-body.ts';

const code='CASE-'+'A'.repeat(32);

test('consultation client checks profile, retains structured missing fields and uses binary audio',async t=>{
  const requests=[];
  t.mock.method(globalThis,'fetch',async(url,init)=>{
    requests.push({url,...init});
    if(url.endsWith('/profile'))return Response.json({snapshot:null});
    if(url.endsWith('/consultation'))return Response.json({error:'profile_incomplete',missing_fields:['monthly_income_toman']},{status:409});
    if(url.endsWith('/audio'))return new Response(new Uint8Array([1,2,3]),{headers:{'Content-Type':'audio/wav'}});
    return Response.json({case_code:code});
  });
  const csrf='csrf-test';
  assert.equal((await consultationApi.missingProfile()).length,4);
  const payload={key:'68a281f8-6dee-4f4a-9b82-ae6cbf1281a1',question:'پرسش',concern:'دغدغه'};
  assert.deepEqual(await consultationApi.create(csrf,payload),{error:'profile_incomplete',missing_fields:['monthly_income_toman']});
  await consultationApi.package(code);
  const file=new File(['RIFFxxxxxxxxWAVE'],'answer.WAV');
  assert.equal(consultationAudioFormat(file),'wav');
  await consultationApi.upload(csrf,code,file);
  await consultationApi.publish(csrf,code);
  const blob=await consultationApi.audio(code);
  assert.equal(blob.type,'audio/wav');
  assert.deepEqual(requests.map(({method,url})=>[method??'GET',url]),[
    ['GET','/api/history/profile'],['POST','/api/history/reviews/consultation'],
    ['GET','/api/history/reviews/'+code+'/package'],['POST','/api/history/specialist/reviews/'+code+'/audio/wav'],
    ['POST','/api/history/specialist/reviews/'+code+'/audio-publish'],['GET','/api/history/reviews/'+code+'/audio'],
  ]);
  assert.equal(requests[3].body,file);
  assert.equal(requests[3].headers['Content-Type'],'audio/wav');
  assert.equal(requests[3].headers['X-CSRF-Token'],csrf);
  assert.equal(consultationAudioFormat({name:'x.mp3',size:CONSULTATION_MAX_AUDIO+1}),null);
  assert.equal(consultationAudioFormat({name:'x.exe',size:12}),null);
});

test('assessment hub filters and chat answers use the same pack and revision',async t=>{
  const requests=[];
  t.mock.method(globalThis,'fetch',async(url,init)=>{
    requests.push({url,...init});
    return Response.json({pack_code:'quick_15',version_code:'quick-1',revision:3,status:'draft',
      next_question:{id:'q2',text:'پرسش',choices:{a:'گزینه'}},result:null});
  });
  await assessmentHubApi.list({category:'سلامت مالی',status:'draft',limit:20,offset:20});
  const state=await assessmentHubApi.start('csrf','quick_15');
  await assessmentHubApi.answer('csrf',state,'a');
  await assessmentHubApi.link('csrf','quick_15');
  assert.equal(requests[0].url,'/api/history/assessments/hub?'+new URLSearchParams({category:'سلامت مالی',status:'draft',limit:'20',offset:'20'}));
  assert.equal(requests[1].url,'/api/history/coach/assessments');
  assert.deepEqual(JSON.parse(requests[2].body),{pack_code:'quick_15',operation:'answer',version_code:'quick-1',
    revision:3,question_id:'q2',answer:'a'});
  assert.equal(requests[2].headers['X-CSRF-Token'],'csrf');
  assert.equal(requests[3].url,'/api/history/assessments/chat');
});

test('BFF allowlist, filters and binary body signing reject unsupported inputs',async t=>{
  const routes=[
    ['POST',['reviews','consultation'],'review-consultation'],
    ['GET',['reviews',code,'package'],'review-package'],['GET',['reviews',code,'audio'],'review-audio'],
    ['POST',['specialist','reviews',code,'audio','mp3'],'review-audio-mp3'],
    ['POST',['specialist','reviews',code,'audio-publish'],'review-audio-publish'],
    ['GET',['assessments','hub'],'assessment-hub'],['POST',['assessments','chat'],'assessment-chat'],
    ['POST',['coach','assessments'],'coach-assessment'],['PUT',['admin','assessment-categories'],'assessment-categories'],
  ];
  for(const [method,path,operation] of routes)assert.equal(coachOperation(path,method),operation);
  assert.equal(coachOperation(['specialist','reviews',code,'audio','exe'],'POST'),undefined);
  assert.equal(coachOperation(['reviews','bad-id','audio'],'GET'),undefined);
  for(const query of ['category=سلامت&limit=20&offset=0','status=not_started'])assert.equal(validAssessmentHubQuery(new URLSearchParams(query)),true);
  for(const query of ['limit=101','offset=-1','status=unknown','category=x&category=y','owner_id=other'])
    assert.equal(validAssessmentHubQuery(new URLSearchParams(query)),false);
  const raw=Buffer.alloc(10_000,129);
  const req=new Request('http://localhost/audio',{method:'POST',headers:{'Content-Type':'audio/mpeg'},body:raw});
  const bounded=await boundedAudioBody(req,'mp3');
  assert.equal(bounded.ok,true);
  assert.equal(signedDocumentBody(Buffer.from(bounded.bytes),'audio/mpeg').toString(),
    'phase4-document-body-v1\n10000\n'+createHash('sha256').update(raw).digest('hex')+'\naudio/mpeg');
  const oversized=new Request(req.url,{method:'POST',headers:{'Content-Type':'audio/mpeg','Content-Length':String(CONSULTATION_MAX_AUDIO+1)},body:'x'});
  assert.deepEqual(await boundedAudioBody(oversized,'mp3'),{ok:false,status:413});
  const invalid=new Request(req.url,{method:'POST',headers:{'Content-Type':'text/html'},body:'x'});
  assert.deepEqual(await boundedAudioBody(invalid,'mp3'),{ok:false,status:415});
  const upstream=t.mock.method(globalThis,'fetch',async()=>{throw new Error('unsigned forwarding');});
  for(const [method,path] of routes){
    const reply=await forwardHistoryProxy(new Request('http://localhost/api/history/'+path.join('/'),{method}),path);
    assert.ok([401,403,404,503].includes(reply.status));
  }
  assert.equal(upstream.mock.callCount(),0);
});

test('hub and consultation cards show the correct status, actions and safe text',async()=>{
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
  const {AssessmentHubCard,isHubPack}=load(web+'src/ui/assessment-hub-panel.tsx');
  const {ConsultationPackageCard}=load(web+'src/ui/review-panels.tsx');
  const item={pack_code:'quick_15',title:'سلامت مالی',description:'توضیح',category:'پایه',level:1,estimated_minutes:5,
    question_count:15,completion_status:'draft'};
  const markup=renderToStaticMarkup(createElement(AssessmentHubCard,{item,recommended:true,onOpen(){},onChat(){}}));
  assert.match(markup,/پیشنهاد مرحلهٔ بعد/);
  assert.match(markup,/ادامه در چت/);
  assert.doesNotMatch(renderToStaticMarkup(createElement(AssessmentHubCard,{item:{...item,completion_status:'submitted'},recommended:false,onOpen(){},onChat(){}})),/ادامه در چت|شروع در چت/);
  assert.equal(isHubPack({pack_code:'memar_ladder_5'}),false);
  const packet=renderToStaticMarkup(createElement(ConsultationPackageCard,{data:{case_code:code,package:{
    question:'<script>private</script>',concern:'بدهی',financial_status:{monthly_income_toman:20},
    assessments:[{pack_code:'quick_15',submitted_at:'2026-12-18T12:00:00Z',result:{score:80}}],
  }}}));
  assert.match(packet,/&lt;script&gt;/);
  assert.match(packet,/درآمد ماهانه/);
  assert.match(packet,/آخرین نتایج ارزیابی/);
  assert.doesNotMatch(packet,/<script>/);
});
