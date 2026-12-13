import {cookie,csrf,freshCookie,INIT,SESSION,secureBrowser,appendCookie,noStore,redirectLocal} from '../../src/auth/initial/index.ts';
import {stagingRequested,stagingProfile} from '../../src/auth/server/private-staging.ts';
import {getActive,productRequest,revokeAlias} from '../../src/auth/initial/index.ts';
import {loginSessionState} from '../../src/auth/server/initial-browser.ts';
import {keycloakCookieExpiry} from '../api/auth/logout/keycloak-cookies.ts';
import {beginLogin} from '../../src/auth/server/start-login.ts';
export const dynamic='force-dynamic';
export const runtime='nodejs';
function html(content:string){
  return '<!doctype html><html lang="fa" dir="rtl"><head>'+
    '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+
    '<title>ورود به دستیار هوشمند مالی</title><style>'+
    ':root{color-scheme:light}*{box-sizing:border-box}body{margin:0;min-height:100vh;'+
    'background:linear-gradient(125deg,#eff6ff,#f8fafc 58%,#fff8d9);color:#0f172a;'+
    'font-family:Tahoma,system-ui,sans-serif;display:grid;place-items:center;padding:24px}'+
    'main{width:min(100%,470px);padding:clamp(24px,5vw,44px);border-radius:22px;'+
    'background:white;box-shadow:0 18px 60px #0a30571c;border:1px solid #dbe6f5}'+
    '.brand{display:flex;align-items:center;gap:10px;background:#f3f8ff;border-bottom:1px solid #dbeafe;border-radius:12px 12px 0 0;padding:12px;font-weight:800;color:#164173} .brand-mark{direction:ltr;display:flex;align-items:end;justify-content:center;gap:3px;width:34px;height:34px;padding-bottom:8px;background:#fff8d9;border:1px solid #ead58d;border-radius:10px}'+
    '.brand-mark i{width:3px;height:6px;background:#164173;border-radius:2px}.brand-mark i:nth-child(2){height:10px}.brand-mark i:nth-child(3){height:15px}h1{font-size:clamp(24px,5vw,30px);'+
    'line-height:1.5;margin:18px 0 8px}p{line-height:1.9;color:#475569}'+
    '.label{padding:12px 16px;background:#f1f5f9;border-radius:12px;font-size:14px}'+
    'button{border:0;border-radius:13px;background:#dbeafe;color:#12355c;cursor:pointer;'+
    'padding:14px 26px;font:700 16px Tahoma,system-ui;width:100%;margin-top:20px}'+
    'button:hover{background:#bfdbfe}button:focus-visible,a:focus-visible{outline:3px solid #a15c12}'+
    'a{color:#0369a1}small{display:block;margin-top:20px;color:#64748b;line-height:1.8}'+
    '.success{color:#166534;background:#ecfdf5;border:1px solid #bbf7d0;'+
    'border-radius:12px;padding:12px}.error{color:#991b1b;background:#fef2f2;'+
    'border-radius:12px;padding:12px}</style></head><body>'+
    '<main><div class="brand"><span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>دستیار هوشمند مالی</div>'+content+
    '</main></body></html>';
}
export async function GET(request:Request):Promise<Response>{
  if(!secureBrowser(request))return new Response('Unavailable',{status:503,headers:noStore});
  try{
    const staging=stagingRequested();
    const reason=new URL(request.url).searchParams.get('reason');
    const current=cookie(request,SESSION);
    let active=current?await getActive(current):null;
    let expired=reason==='session_expired'||Boolean(current&&!active);
    if(active&&staging){
      // The BFF alias can outlive an expired or revoked Product session.
      const reply=await productRequest('daily-quota',active,'');
      const state=loginSessionState(reply.status===401&&!reply.sessionInvalid?503:reply.status);
      if(state==='expired'){
        await revokeAlias(current!);
        active=null;
        expired=true;
      }else if(state==='unavailable'){
        return new Response('Unavailable',{status:503,headers:noStore});
      }
    }
    if(active&&staging)return redirectLocal('/');
    if(active){
      const label=stagingRequested()?'نشست دعوت‌شدهٔ معتبر':
        active.ownerId===process.env.AUTH_CI_DEMO_OWNER_A?'حساب نمایشی الف'
        :active.ownerId===process.env.AUTH_CI_DEMO_OWNER_B?'حساب نمایشی ب'
        :'نشست آزمایشی معتبر';
      const content=html('<h1>مدیریت نشست</h1><p class="label">'+label+
        ' — نشست فعال است</p><p><a href="/">بازگشت به گفت‌وگوی خصوصی</a></p>'+
        '<form method="post" action="/api/auth/logout">'+
        '<input type="hidden" name="csrf" value="'+csrf(current!)+'">'+
        '<button type="submit" data-testid="logout-submit">خروج از حساب کاربری</button></form>');
      return new Response(content,{headers:{...noStore,'Referrer-Policy':'same-origin','Content-Type':'text/html; charset=utf-8',
        'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'"}});
    }
    const init=freshCookie();
    if(staging&&reason!=='auth_failed'){
      const authorize=await beginLogin(init);
      const response=new Response(null,{status:303,headers:{...noStore,
        Location:authorize.href,'Referrer-Policy':'no-referrer'}});
      if(expired){
        appendCookie(response,SESSION,'',0);
        for(const value of keycloakCookieExpiry())response.headers.append('Set-Cookie',value);
      }
      appendCookie(response,INIT,init,180);
      return response;
    }
    // A native same-origin form POST obtains a 303 to this precise IdP.
    // CSP form-action also checks the redirect target, not only POST /api/auth/login.
    // Allow ONLY the statically provisioned loopback Keycloak origin in this
    // isolated CI demo; never accept a query/body-selected origin.
    const idpOrigin=stagingRequested()?stagingProfile().idp_authorization_origin:
      process.env.AUTH_CI_IDP_AUTHORIZATION_ORIGIN??'';
    if(!stagingRequested()){
      const match=/^http:\/\/127\.0\.0\.1:([0-9]{1,5})$/.exec(idpOrigin);
      const port=match?Number(match[1]):0;
      if(!match||port<1||port>65535)throw new Error('CI_PINNED_IDP_REQUIRED');
    }
    const formPolicy="default-src 'none'; style-src 'unsafe-inline'; form-action 'self' "+idpOrigin+"; base-uri 'none'";
    const result=reason==='logged_out'
      ?'<p class="success" data-testid="logout-success">خروج با ابطال تأییدشدهٔ نشست انجام شد.</p>'
      :reason==='session_expired'
      ?'<p class="error">نشست شما پایان یافته است؛ دوباره وارد شوید.</p>'
      :reason==='auth_failed'
      ?'<p class="error" data-testid="login-error">درخواست ورود معتبر نبود؛ دوباره تلاش کنید.</p>':'';
    const accountText=stagingRequested()?
      '<p>برای ادامه از حساب دعوت‌شدهٔ خود استفاده کنید؛ هر نشست فقط تاریخچهٔ خصوصی خود را می‌بیند.</p>':
      '<p>با یکی از حساب‌های مصنوعی «نمایشی الف» یا «نمایشی ب» وارد شوید؛ هر حساب فقط تاریخچهٔ خودش را می‌بیند.</p>'+
      '<p class="label">تاریخچهٔ نمونهٔ سپهر و دماوند؛ اطلاعات غیرواقعی.</p>';
    const text=html('<h1>ورود به دستیار هوشمند مالی</h1>'+result+(staging?'':accountText)+
      '<form method="post" action="/api/auth/login">'+
      '<input type="hidden" name="csrf" value="'+csrf(init)+'">'+
      '<button type="submit" data-testid="login-submit">'+(staging?'تلاش مجدد برای ورود':'ورود')+'</button></form>');
    const response=new Response(text,{headers:{...noStore,'Referrer-Policy':'same-origin','Content-Type':'text/html; charset=utf-8',
      'Content-Security-Policy':formPolicy}});
    appendCookie(response,SESSION,'',0);
    appendCookie(response,INIT,init,180);
    return response;
  }catch{
    if(stagingRequested()&&new URL(request.url).searchParams.get('reason')!=='auth_failed')
      return redirectLocal('/login?reason=auth_failed');
    return new Response('Unavailable',{status:503,headers:noStore});
  }
}
