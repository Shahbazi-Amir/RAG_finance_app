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
import {workspacePanels,panelStyles,type WorkspacePanelKey} from './panel-slots';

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
  const slots=workspacePanels(role,{authenticated:Boolean(access),admin:access?.admin,specialist:access?.specialist,hr:Boolean(access?.organizations.length)});
  function content(key:WorkspacePanelKey){
    switch(key){
      case 'workspace':return role==='admin'?<AdminPanel csrf={csrf}/>:
        role==='specialist'?<SpecialistPanel csrf={csrf}/>:<HrPanel organizations={access?.organizations??[]}/>;
      case 'enrichment':return <EnrichmentPanel csrf={csrf}/>;
      case 'consultation':return <SpecialistPanel csrf={csrf} isAdmin/>;
      case 'billing':return <BillingAdminPanel csrf={csrf}/>;
      case 'support':return <SupportPanel csrf={csrf} admin/>;
      case 'qa-bank':return <QaBankPanel/>;
    }
  }
  return <main className="role-workspace" dir="rtl">
    <header className="role-workspace-heading">
      <span className="advisor-mark" aria-hidden="true"><i/><i/><i/></span>
      <h1>{workspaceTitles[role]}</h1>
    </header>
    <div className="coach-panel">
      {failed||access&&!permitted?<p role="alert">دسترسی به این پنل تأیید نشد.</p>:
        !access?<p role="status">در حال بررسی دسترسی…</p>:
        <Tabs defaultValue="workspace" dir="rtl" className={panelStyles.root}>
          <TabsList className="flex h-auto w-full max-w-full flex-wrap justify-start gap-1">
            {slots.map(({key,title,icon:Glyph})=><TabsTrigger key={key} value={key}
              className="min-h-11 max-w-full gap-2 whitespace-normal text-start">
              <Glyph size={18} strokeWidth={1.85} className="shrink-0" aria-hidden="true"/>
              <span className="min-w-0 wrap-anywhere">{key==='workspace'?workspaceTitles[role]:title}</span>
            </TabsTrigger>)}
          </TabsList>
          {slots.map(({key})=><TabsContent key={key} value={key} className="min-w-0 max-w-full">{content(key)}</TabsContent>)}
        </Tabs>}
    </div>
  </main>;
}
