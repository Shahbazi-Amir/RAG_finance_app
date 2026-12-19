import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {runInNewContext} from 'node:vm';

const script=await readFile(new URL(
  '../../../infra/arvan-staging/themes/moshaver-mali/login/resources/js/recovery-help.js',
  import.meta.url,
),'utf8');

function render(hrefs,{lang='fa',login=true,resetInput=null}={}){
  const disclosures=[];
  const form={
    querySelectorAll:()=>hrefs.map(href=>({href})),
    after:element=>disclosures.push(element),
  };
  const page=new URL('https://idp.example.test/realms/sandbox/login-actions/authenticate');
  const document={
    documentElement:{lang},
    getElementById:id=>id==='kc-reset-password-form'&&resetInput?{querySelector:()=>resetInput}:login&&id==='kc-form-login'?form:null,
    createElement:tag=>({tag,children:[],append(...elements){this.children.push(...elements);}}),
    addEventListener:(event,callback)=>{
      assert.equal(event,'DOMContentLoaded');
      callback();
    },
  };
  runInNewContext(script,{document,URL,window:{location:page}});
  return disclosures;
}

test('native Keycloak recovery link is the sole recovery action when enabled',()=>{
  assert.deepEqual(render(['/realms/sandbox/login-actions/reset-credentials?client_id=fixture']),[]);
});

test('disabled recovery keeps the localized support disclosure and trusts no foreign link',()=>{
  const [disclosure]=render(['https://external.test/realms/sandbox/login-actions/reset-credentials']);
  assert.equal(disclosure.tag,'details');
  assert.equal(disclosure.children[0].textContent,'فراموشی رمز عبور');
  assert.match(disclosure.children[1].textContent,/پشتیبانی/);
  assert.equal(render([], {lang:'en'})[0].children[0].textContent,'Forgot password');
});

test('no support disclosure is injected on pages without the login form',()=>{
  assert.deepEqual(render([],{login:false}),[]);
});

test('native recovery form uses a bounded email input without a second recovery action',()=>{
  const input={};
  assert.deepEqual(render([],{login:false,resetInput:input}),[]);
  assert.deepEqual(input,{type:'email',required:true,maxLength:254,autocomplete:'email'});
});
