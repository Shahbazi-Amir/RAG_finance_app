import {beginLogin} from '../../../../src/auth/server/start-login.ts';
import {stagingRequested} from '../../../../src/auth/server/private-staging.ts';
import {INIT,cookie,csrf,mutationAllowed,noStore,redirectLocal} from
  '../../../../src/auth/initial/index.ts';

export const runtime='nodejs';
export const dynamic='force-dynamic';
export async function POST(request:Request):Promise<Response>{
  const initiator=cookie(request,INIT);
  if(!initiator)return new Response('Login denied',{status:403,headers:noStore});
  try{
    if(!request.headers.get('content-type')?.startsWith('application/x-www-form-urlencoded')||
       Number(request.headers.get('content-length')??'0')>4096)
      return new Response('Login denied',{status:403,headers:noStore});
    const form=await request.formData();
    if([...form.keys()].join(',')!=='csrf'||typeof form.get('csrf')!=='string'||
       !mutationAllowed(request,String(form.get('csrf')),csrf(initiator)))
      return new Response('Login denied',{status:403,headers:noStore});
    const url=await beginLogin(initiator);
    const response=new Response(null,{status:303,headers:{...noStore,Location:url.toString()}});
    return response;
  }catch{
    if(stagingRequested())return redirectLocal('/login?reason=auth_failed');
    return new Response('Login unavailable',{status:503,headers:noStore});
  }
}
