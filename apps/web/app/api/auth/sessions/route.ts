import {SESSION,cookie,csrf,getActive,mutationAllowed,noStore,productRequest,secureBrowser}
  from '../../../../src/auth/initial/index.ts';
import {stagingRequested} from '../../../../src/auth/server/private-staging.ts';
import {boundedJsonBody} from '../../../../src/history/bounded-body.ts';

export const runtime='nodejs';
export const dynamic='force-dynamic';
const sessionId=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
function error(status:number){
  return Response.json({error:status===401?'AUTH_REQUIRED':'SESSIONS_UNAVAILABLE'},{status,headers:noStore});
}

async function respond(request:Request, action?:string){
  if(!stagingRequested())return error(404);
  if(!secureBrowser(request))return error(503);
  const handle=cookie(request,SESSION);
  if(!handle)return error(401);
  try{
    const active=await getActive(handle);
    if(!active)return error(401);
    const reply=await productRequest(action?'session-device-action':'session-devices',active,'','',action??'');
    if(reply.status===401&&!reply.sessionInvalid)return error(503);
    return new Response(reply.body,{status:reply.status,headers:{...noStore,'Content-Type':'application/json'}});
  }catch{return error(503);}
}
export async function GET(request:Request){
  if(new URL(request.url).search)return error(422);
  return respond(request);
}
export async function POST(request:Request){
  const handle=cookie(request,SESSION);
  if(!handle)return error(401);
  try{
    if(new URL(request.url).search||!mutationAllowed(request,request.headers.get('x-csrf-token')??'',csrf(handle))||
       !request.headers.get('content-type')?.startsWith('application/json'))return error(403);
    const body=await boundedJsonBody(request,1024);
    if(!body.ok)return error(body.status);
    const doc=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(body.bytes));
    if(doc&&doc.action==='revoke_others'&&Object.keys(doc).length===1)
      return respond(request,JSON.stringify({action:'revoke_others'}));
    if(doc&&doc.action==='revoke'&&Object.keys(doc).length===2&&
       typeof doc.target==='string'&&sessionId.test(doc.target))
      return respond(request,JSON.stringify({action:'revoke',target:doc.target}));
    return error(422);
  }catch{return error(422);}
}
