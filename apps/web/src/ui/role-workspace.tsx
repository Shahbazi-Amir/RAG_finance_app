'use client';

import {useEffect,useState} from 'react';
import {api} from '../history/client';
import {AdminPanel,HrPanel,type CoachAccess} from './admin-panels';
import {SpecialistPanel} from './review-panels';
import {EnrichmentPanel} from './enrichment-panel';
import {QaBankPanel} from './qa-bank-panel';
import {BillingAdminPanel} from './billing-panel';
import {SupportPanel} from './support-panel';
import {Tabs,TabsContent,TabsList,TabsTrigger} from '../components/ui/tabs';

import {workspaceTitles,type WorkspaceRole} from './workspace-roles';

export function RoleWorkspace({role,csrf,initialAccess}:{
  role:WorkspaceRole;csrf:string;initialAccess?:CoachAccess;
}){
  const [access,setAccess]=useState(initialAccess);
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    if(initialAccess)return;
    const controller=new AbortController();
    void api('coach-access','GET',undefined,controller.signal)
      .then(value=>{if(!controller.signal.aborted)setAccess(value as CoachAccess);})
      .catch(()=>{if(!controller.signal.aborted)setFailed(true);});
    return ()=>controller.abort();
  },[initialAccess]);
  const permitted=role==='admin'?access?.admin:role==='specialist'?access?.specialist:Boolean(access?.organizations.length);
  return <main className="role-workspace" dir="rtl">
    <header className="role-workspace-heading">
      <span className="advisor-mark" aria-hidden="true"><i/><i/><i/></span>
      <h1>{workspaceTitles[role]}</h1>
    </header>
    <div className="coach-panel">
      {failed||access&&!permitted?<p role="alert">دسترسی به این پنل تأیید نشد.</p>:
        !access?<p role="status">در حال بررسی دسترسی…</p>:
        <Tabs defaultValue="workspace" dir="rtl">
          <TabsList className="flex flex-wrap">
            <TabsTrigger value="workspace">{workspaceTitles[role]}</TabsTrigger>
            {(access.admin||access.specialist)&&<TabsTrigger value="enrichment">غنی‌سازی دانش</TabsTrigger>}
            {access.admin&&role==='admin'&&<TabsTrigger value="consultation">کارتابل مشاوره</TabsTrigger>}
            {access.admin&&role==='admin'&&<><TabsTrigger value="billing">مدیریت پلن‌ها</TabsTrigger>
              <TabsTrigger value="support">تیکت‌های پشتیبانی</TabsTrigger></>}
            <TabsTrigger value="qa-bank">بانک سؤالات</TabsTrigger>
          </TabsList>
          <TabsContent value="workspace">{role==='admin'?<AdminPanel csrf={csrf}/>:
            role==='specialist'?<SpecialistPanel csrf={csrf}/>:<HrPanel organizations={access.organizations}/>}</TabsContent>
          {(access.admin||access.specialist)&&<TabsContent value="enrichment"><EnrichmentPanel csrf={csrf}/></TabsContent>}
          {access.admin&&role==='admin'&&<TabsContent value="consultation"><SpecialistPanel csrf={csrf} isAdmin/></TabsContent>}
          {access.admin&&role==='admin'&&<><TabsContent value="billing"><BillingAdminPanel csrf={csrf}/></TabsContent>
            <TabsContent value="support"><SupportPanel csrf={csrf} admin/></TabsContent></>}
          <TabsContent value="qa-bank"><QaBankPanel/></TabsContent>
        </Tabs>}
    </div>
  </main>;
}
