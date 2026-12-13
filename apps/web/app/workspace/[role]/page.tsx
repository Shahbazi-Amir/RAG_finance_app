import {headers} from 'next/headers';
import {notFound,redirect} from 'next/navigation';
import {getActive,revokeAlias} from '../../../src/auth/server/initial-store';
import {SESSION,cookie,csrf,secureBrowser} from '../../../src/auth/server/initial-browser';
import {stagingRequested} from '../../../src/auth/server/private-staging';
import {productRequest} from '../../../src/auth/server/product-session';
import {RoleWorkspace} from '../../../src/ui/role-workspace';
import {workspaceTitles,type WorkspaceRole} from '../../../src/ui/workspace-roles';
import type {CoachAccess} from '../../../src/ui/admin-panels';
import '../../history/history.css';

export default async function Page({params}:{params:Promise<{role:string}>}){
  const {role}=await params;
  if(!Object.hasOwn(workspaceTitles,role)||process.env.DEPLOY_MODE==='ip_test'||
     !stagingRequested()&&process.env.AUTH_CI_LOGIN_MODE!=='true')notFound();

  const request=new Request('http://127.0.0.1',{headers:await headers()});
  if(!secureBrowser(request))notFound();
  const handle=cookie(request,SESSION);
  if(!handle)redirect('/login');
  const active=await getActive(handle).catch(()=>undefined);
  if(active===undefined)return <p role="alert">تأیید نشست در دسترس نیست.</p>;
  if(!active)redirect('/login?reason=session_expired');

  const result=await productRequest('coach-access',active).catch(()=>undefined);
  if(result?.status===401&&result.sessionInvalid){
    await revokeAlias(handle);
    redirect('/login?reason=session_expired');
  }
  if(result?.status!==200)notFound();
  let access:CoachAccess;
  try{access=JSON.parse(result.body) as CoachAccess;}
  catch{notFound();}
  const permitted=role==='admin'?access?.admin===true:role==='specialist'?access?.specialist===true:
    Array.isArray(access?.organizations)&&access.organizations.length>0;
  if(!permitted)notFound();
  return <RoleWorkspace key={role} role={role as WorkspaceRole} csrf={csrf(handle)} initialAccess={access}/>;
}
