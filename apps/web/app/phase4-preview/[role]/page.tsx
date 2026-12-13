import {notFound} from 'next/navigation';
import {RoleWorkspace} from '../../../src/ui/role-workspace';
import {workspaceTitles,type WorkspaceRole} from '../../../src/ui/workspace-roles';
import '../../history/history.css';

export const dynamic='force-dynamic';
export const metadata={referrer:'same-origin'} as const;

export default async function Page({params}:{params:Promise<{role:string}>}){
  const {role}=await params;
  if(process.env.DEPLOY_MODE!=='ip_test'||!Object.hasOwn(workspaceTitles,role))notFound();
  return <RoleWorkspace key={role} role={role as WorkspaceRole} csrf="preview"/>;
}
