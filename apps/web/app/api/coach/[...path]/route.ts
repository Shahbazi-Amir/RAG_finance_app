import {forwardHistoryProxy} from '../../../../src/history/proxy';

type Context = { params: Promise<{path: string[]}> };

export async function GET(request:Request,{params}:Context){
  return forwardHistoryProxy(request,['coach',...(await params).path]);
}

export async function POST(request:Request,{params}:Context){
  return forwardHistoryProxy(request,['coach',...(await params).path]);
}

export async function PATCH(request:Request,{params}:Context){
  const [plan,tasks,id,...rest]=(await params).path;
  return plan==='plan'&&tasks==='tasks'&&id&&!rest.length
    ? forwardHistoryProxy(request,['actions',id])
    : new Response(null,{status:404});
}
