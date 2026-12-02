import {INIT,SESSION,cookie,csrf,mutationAllowed,noStore} from
  '../../../../src/auth/initial/index.ts';
import {getActive,revokeAlias,appendCookie,redirectLocal} from '../../../../src/auth/initial/index.ts';
import {productRequest} from '../../../../src/auth/initial/index.ts';
import {keycloakCookieExpiry,keycloakLogoutUrl} from './keycloak-cookies.ts';
import {randomUUID} from 'node:crypto';
import {stagingRequested,stagingProfile} from '../../../../src/auth/server/private-staging.ts';
export const runtime='nodejs';
export const dynamic='force-dynamic';
async function expired(handle:string):Promise<Response>{
  await revokeAlias(handle);
  const response=redirectLocal('/login?reason=session_expired');
  appendCookie(response,SESSION,'',0);
  appendCookie(response,INIT,'',0);
  for(const value of keycloakCookieExpiry())response.headers.append('Set-Cookie',value);
  return response;
}
export async function POST(request:Request):Promise<Response>{
  const handle=cookie(request,SESSION);
  if(!handle)return new Response('Login required',{status:401,headers:noStore});
  try{
    if(!request.headers.get('content-type')?.startsWith('application/x-www-form-urlencoded'))
      return new Response('CSRF denied',{status:403,headers:noStore});
    const form=await request.formData();
    if([...form.keys()].join(',')!=='csrf'||typeof form.get('csrf')!=='string'||
       !mutationAllowed(request,String(form.get('csrf')),csrf(handle)))
      return new Response('CSRF denied',{status:403,headers:noStore});
    const active=await getActive(handle);
    if(!active)return stagingRequested()?await expired(handle):
      new Response('Login required',{status:401,headers:noStore});
    // This demo calls real API #50 with the SAME trusted Product Session
    // (not the opaque browser handle). Never claim Logout for 401/503/unknown.
    const profile=stagingRequested()?stagingProfile():null;
    if(!profile&&process.env.AUTH_CI_DEMO_MODE!=='true')return new Response(
      'خروج هنوز به ابطال سروری متصل نشده است.',{status:503,headers:noStore});
    const endSession=profile?keycloakLogoutUrl(profile.idp_authorization_origin,profile.public_origin,active.idTokenHint):null;
    const operationId=randomUUID();
    const result=await productRequest('revoke',active,'',operationId);
    if(result.status===401&&result.sessionInvalid&&stagingRequested())return await expired(handle);
    if(result.status!==200)return new Response('تأیید ابطال دریافت نشد؛ نتیجهٔ خروج نامعلوم است.',
      {status:503,headers:{...noStore,'Content-Type':'text/plain; charset=utf-8'}});
    let receipt:unknown;
    try{receipt=JSON.parse(result.body);}catch{return new Response(
      'رسید ابطال معتبر نیست.',{status:503,headers:noStore});}
    if(!receipt||typeof receipt!=='object'||
       (receipt as Record<string,unknown>).state!=='REVOKED_COMMITTED'||
       (receipt as Record<string,unknown>).operation_id!==operationId)
      return new Response('رسید ابطال معتبر نیست.',{status:503,headers:noStore});
    await revokeAlias(handle);
    const response=endSession?new Response(null,{status:303,headers:{
      ...noStore,Location:endSession.href,'Referrer-Policy':'no-referrer',
    }}):redirectLocal('/login?reason=logged_out');
    appendCookie(response,SESSION,'',0);
    appendCookie(response,INIT,'',0);
    // Keycloak needs its own browser cookies to identify the SSO session.
    if(!endSession)for(const value of keycloakCookieExpiry())response.headers.append('Set-Cookie',value);
    return response;
  }catch{return new Response('Logout unavailable',{status:503,headers:noStore});}
}
