import test from 'node:test';
import assert from 'node:assert/strict';
import {ledgerApi,selectableLedgerRows} from '../../../apps/web/src/history/client.ts';
import {validLedgerQuery} from '../../../apps/web/src/auth/server/product-session.ts';
import {boundedMultipartBody,LEDGER_MAX_MULTIPART} from '../../../apps/web/src/history/bounded-body.ts';
import {forwardHistoryProxy} from '../../../apps/web/src/history/proxy.ts';

test('ledger client sends exact filters, write methods, CSRF and import bodies', async t=>{
  const requests=[];
  t.mock.method(globalThis,'fetch',async(url,init)=>{
    requests.push({url,...init});
    return Response.json({items:[],rows:[],preview_id:'preview'});
  });
  const csrf='csrf-example', id='68a281f8-6dee-4f4a-9b82-ae6cbf1281a1';
  const fields={direction:'expense',amount_toman:'۱۵۰۰',category:'خرید',
    occurred_at:'2026-12-18T12:00',description:'',account:null};
  await ledgerApi.list({direction:'expense',category:'خرید روزانه',limit:26,offset:25});
  await ledgerApi.monthly('2026-12');
  await ledgerApi.save(csrf,fields);
  await ledgerApi.save(csrf,fields,id);
  await ledgerApi.remove(csrf,id);
  const input={kind:'tabular',file:new File(['amount,date\n10,2026-12-18'],'statement.csv')};
  const selection={preview_id:'preview',selected:[1,3]};
  await ledgerApi.preview(csrf,input);
  await ledgerApi.confirm(csrf,input,selection);
  await ledgerApi.preview(csrf,{kind:'sms',text:'واریز ۱۵۰۰ تومان'});
  await ledgerApi.confirm(csrf,{kind:'sms',text:'واریز ۱۵۰۰ تومان'},selection);
  const base='/api/history/ledger';
  assert.deepEqual(requests.map(({method,url})=>[method,url]),[
    ['GET',base+'?direction=expense&category='+encodeURIComponent('خرید')+'+'+encodeURIComponent('روزانه')+'&limit=26&offset=25'],
    ['GET',base+'/monthly?month=2026-12'],['POST',base],['PUT',base+'/'+id],['DELETE',base+'/'+id],
    ['POST',base+'/tabular/preview'],['POST',base+'/tabular/confirm'],['POST',base+'/sms/preview'],['POST',base+'/sms/confirm'],
  ]);
  assert.ok(requests.slice(2).every(r=>r.credentials==='same-origin'&&r.headers['X-CSRF-Token']===csrf));
  assert.deepEqual(JSON.parse(requests[3].body),fields);
  assert.equal(requests[4].body,undefined);
  assert.equal(requests[5].body.get('file').name,'statement.csv');
  assert.equal(requests[5].body.has('selection'),false);
  assert.deepEqual(JSON.parse(requests[6].body.get('selection')),selection);
  assert.equal(requests[6].headers['Content-Type'],undefined);
  assert.deepEqual(JSON.parse(requests[8].body),{text:'واریز ۱۵۰۰ تومان',...selection});
});

test('selection excludes invalid rows and both kinds of duplicates',()=>{
  const transaction={amount_toman:1500};
  assert.deepEqual(selectableLedgerRows([
    {row:1,transaction}, {row:2,transaction,duplicate_in_input:true},
    {row:3,transaction,duplicate_in_ledger:true}, {row:4,error:'INVALID_STATEMENT_ROW'},
    {row:5,transaction,duplicate_in_ledger:true,duplicate_in_input:true}, {row:6,transaction},
  ]),[1,6]);
});

test('signed ledger queries reject unknown filters, duplicates and unexpected mutation queries',()=>{
  const valid=(operation,query)=>validLedgerQuery(operation,new URLSearchParams(query));
  assert.equal(valid('ledger-list','direction=expense&category=خرید&limit=26&offset=25'),true);
  assert.equal(valid('ledger-list','limit=26&limit=27'),false);
  assert.equal(valid('ledger-list','owner_id=another'),false);
  assert.equal(valid('ledger-list','limit=251'),false);
  assert.equal(valid('ledger-monthly','month=2026-12'),true);
  assert.equal(valid('ledger-monthly','month=2026-13'),false);
  assert.equal(valid('ledger-monthly',''),false);
  assert.equal(valid('ledger-delete','category=other'),false);
});

test('multipart confirmation uses the ledger byte ceiling',async()=>{
  const contentType='multipart/form-data; boundary=example';
  const request=new Request('http://localhost/api/history/ledger/tabular/confirm',{
    method:'POST',headers:{'content-type':contentType},body:new Uint8Array(LEDGER_MAX_MULTIPART),
  });
  assert.equal((await boundedMultipartBody(request,LEDGER_MAX_MULTIPART)).ok,true);
  const oversized=new Request(request.url,{
    method:'POST',headers:{'content-type':contentType,'content-length':String(LEDGER_MAX_MULTIPART+1)},body:'x',
  });
  assert.deepEqual(await boundedMultipartBody(oversized,LEDGER_MAX_MULTIPART),{ok:false,status:413});
});

test('ledger paths cannot fall through to an unsigned upstream',async t=>{
  const upstream=t.mock.method(globalThis,'fetch',async()=>{throw new Error('unsigned forwarding');});
  for(const [method,path] of [['GET',['ledger']],['POST',['ledger','tabular','confirm']],['DELETE',['ledger','bad-id']]]){
    const reply=await forwardHistoryProxy(new Request('http://localhost/api/history/'+path.join('/'),{method}),path);
    assert.ok([401,403,404,503].includes(reply.status));
  }
  assert.equal(upstream.mock.callCount(),0);
});
