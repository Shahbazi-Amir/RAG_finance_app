'use client';

import {useCallback,useEffect,useLayoutEffect,useRef,useState,type FormEvent} from 'react';
import {Button} from '../../src/components/ui/button';
import {CoachQuickActions,CoachWidgets,OnboardingWizard,coachLesson,decodeCoachReply,requestCoachTurn,type CoachReply,type CoachTool,type Widget} from '../../src/ui/cleo';
import {Icon,academyHref,useShellRail} from '../../src/ui/shell-icons';
import {ChatAssessmentCard} from '../../src/ui/assessment-hub-panel';
import {BillingPanel} from '../../src/ui/billing-panel';
import {SupportPanel} from '../../src/ui/support-panel';
import {UnifiedModal} from '../../src/ui/unified-modal';
import {availablePanels,panelEnabled,panelSlots,isPagePanel,type PagePanel} from '../../src/ui/panel-slots';
import {BidiText,ChatUiCards,CoachPanel,CoachNavigation,CoachContextStrip,ChatWelcome,useCoachContext,coachTabs,type AssessmentExitGuard,type CoachTab} from '../../src/ui/coach-panels';
import {tomanLabel} from '../../src/ui/money-field';
import {ChatMenu,CopyMessage,FolderMenu,sendOnEnter} from '../../src/ui/chat-controls';
import ModalShell from '../../src/ui/modal-shell';
import {api,decodeChatUiCards,failureLabel,HistoryFailure,type ChatUiCard} from '../../src/history/client';

const actor='member-1' as const;
type Actor=typeof actor;
type Turn={id:string;question:string;reply?:string;cards:ChatUiCard[];widgets?:Widget[];tool?:CoachTool;lesson?:string[];quick?:string;history?:string[];connected?:boolean;
  error?:string;destination?:'assessment'|'actions';proposal?:Proposal};
type Thread={id:string;turns:Turn[];folder?:string;title?:string;pinned?:boolean;archived?:boolean;deleted?:boolean};
type Menu={trigger:HTMLButtonElement;kind:'folder'|'thread'|'account';id:string};
type Edit={kind:'create-folder'|'rename-folder'|'delete-folder'|'rename-thread'|'delete-thread'|'move-thread';id:string};
const historyKey='phase4-preview-history-v1';
const newId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('');

const proposalLabels:Record<string,string>={
  monthly_income:'درآمد ماهانه',monthly_expenses:'هزینهٔ ماهانه',
  monthly_installments:'اقساط ماهانه',emergency_fund:'موجودی صندوق اضطراری',
};
type Proposal={id:string;amounts:Record<string,string>;saved?:boolean;dismissed?:boolean};

function decodeProposal(card:unknown):Proposal|undefined{
  if(!card||typeof card!=='object')return;
  const {kind,proposal_id,amounts}=card as {kind?:unknown;proposal_id?:unknown;amounts?:unknown};
  if(kind!=='profile_update_proposal'||typeof proposal_id!=='string'||!/^[a-f0-9]{32}$/.test(proposal_id)
     ||!amounts||typeof amounts!=='object'||Array.isArray(amounts))return;
  const entries=Object.entries(amounts);
  if(!entries.length||!entries.every(([key,value])=>Object.hasOwn(proposalLabels,key)
    &&typeof value==='string'&&/^[0-9]{1,19}$/.test(value)))return;
  return {id:proposal_id,amounts:Object.fromEntries(entries)};
}

function ProfileProposal({proposal,onSaved,onDismiss}:{proposal:Proposal;onSaved:()=>void;onDismiss:()=>void}){
  const pending=useRef(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  async function confirm(){
    if(pending.current||proposal.saved)return;
    pending.current=true;setBusy(true);setError('');
    try{
      const response=await api('profile/chat-proposals/confirm','POST',{proposal_id:proposal.id},undefined,'preview') as {saved?:boolean};
      if(response.saved!==true)throw new Error('Unconfirmed profile');
      onSaved();
      window.dispatchEvent(new Event('coach-context-updated'));
    }catch(cause){
      setError(cause instanceof HistoryFailure&&[404,409].includes(cause.status)?
        'پیشنهاد منقضی شده یا پرونده تغییر کرده است. دوباره درخواست ثبت بدهید.':failureLabel(cause));
    }finally{pending.current=false;setBusy(false);}
  }
  const amounts=<span className="profile-proposal-amounts">{Object.entries(proposal.amounts).map(([field,value])=>
    <span key={field}>{proposalLabels[field]} ({<BidiText text={tomanLabel(BigInt(value))}/>})</span>)}</span>;
  if(proposal.dismissed)return null;
  if(proposal.saved)return <div className="profile-proposal profile-proposal-saved" role="status">
    <span aria-hidden="true">✓</span> {amounts} در پروندهٔ مالی ثبت شد.
  </div>;
  return <section className="profile-proposal" aria-label="پیشنهاد ثبت در پرونده">
    <strong>پیشنهاد ثبت</strong>{amounts}
    <div className="profile-proposal-actions">
      <button type="button" className="primary" disabled={busy} onClick={()=>void confirm()}>
        {busy?'در حال ثبت…':'تأیید و ثبت'}
      </button>
      <button type="button" className="secondary" disabled={busy} onClick={onDismiss}>انصراف</button>
    </div>
    {error&&<p role="alert">{error}</p>}
  </section>;
}

function threadTitle(thread:Thread){
  const first=thread.turns[0]?.question.trim().replace(/\s+/gu,' ');
  if(!first)return thread.title??'گفت‌وگوی تازه';
  return thread.title??([...first].length>72?[...first].slice(0,72).join('')+'…':first);
}

export default function Preview(){
  const [tab,setTab]=useState<PagePanel>('chat');
  const [coachTarget,setCoachTarget]=useState<string>();
  const [chatAssessmentPack,setChatAssessmentPack]=useState<string>();
  const assessmentExit=useRef<AssessmentExitGuard['current']>(null);
  const [access,setAccess]=useState(false);
  const tabs=availablePanels({authenticated:access});
  const [connected,setConnected]=useState(true);
  const [drafts,setDrafts]=useState<Record<string,string>>({});
  const [threads,setThreads]=useState<Partial<Record<Actor,Thread[]>>>({});
  const [folders,setFolders]=useState<Partial<Record<Actor,string[]>>>({});
  const [selections,setSelections]=useState<Partial<Record<Actor,string>>>({});
  const [restored,setRestored]=useState(false);
  const [mobileOpen,setMobileOpen]=useState(false);
  const {sidebarCollapsed,toggleRail,focus,setFocus}=useShellRail();
  const [openFolders,setOpenFolders]=useState<Record<string,boolean>>({});
  const [menu,setMenu]=useState<Menu>();
  const [edit,setEdit]=useState<Edit>();
  const [editValue,setEditValue]=useState('');
  const [editError,setEditError]=useState('');
  const [revision,setRevision]=useState(0);
  const [error,setError]=useState('');
  const [accessRetry,setAccessRetry]=useState(0);
  const quickChoices=useRef<Record<string,string>>({});
  const freshThreadIds=useRef<Partial<Record<Actor,string>>>({});
  const pending=useRef(new Map<string,AbortController>());
  const [pendingIds,setPendingIds]=useState<string[]>([]);
  const scrolls=useRef<Record<string,number>>({});
  const seenTurnCount=useRef(0);
  const activePane=useRef('');
  const messagePane=useRef<HTMLDivElement>(null);
  const questionInput=useRef<HTMLTextAreaElement>(null);
  const onboarding=useRef<HTMLDialogElement>(null);
  const [lesson,setLesson]=useState<string[]>();
  const openOnboarding=()=>onboarding.current?.showModal();
  const folderList=useRef<HTMLDetailsElement>(null);
  const editDialog=useRef<HTMLDialogElement>(null);
  const archiveDialog=useRef<HTMLDialogElement>(null);
  const planDialog=useRef<HTMLDialogElement>(null);
  const supportDialog=useRef<HTMLDialogElement>(null);
  const [planOpen,setPlanOpen]=useState(false);
  const [supportOpen,setSupportOpen]=useState(false);
  const context=useCoachContext(access?actor:undefined,tab,revision);
  const actorThreads=threads[actor]??[];
  const actorFolders=folders[actor]??[];
  const selected=selections[actor];
  const draftKey=actor+':'+(selected??'new');
  const question=drafts[draftKey]??'';
  const thread=actorThreads.find(item=>item.id===selected&&!item.deleted&&!item.archived);
  const visibleThreads=actorThreads.filter(item=>!item.deleted&&!item.archived)
    .sort((left,right)=>Number(Boolean(right.pinned))-Number(Boolean(left.pinned)));
  const sending=Boolean(selected&&pendingIds.includes(selected));
  const closeMenu=useCallback(()=>setMenu(undefined),[]);

  useEffect(()=>{
    try{
      const history=JSON.parse(sessionStorage.getItem(historyKey)??'null') as
        {threads:typeof threads;folders:typeof folders;actor?:string;selected?:string;
          selections?:typeof selections;scrolls?:Record<string,number>}|null;
      if(history?.threads&&history.folders){
        setThreads({[actor]:history.threads[actor]});
        setFolders({[actor]:history.folders[actor]});
        setSelections({[actor]:history.selections?.[actor]??(history.actor===actor?history.selected:undefined)});
        scrolls.current=history.scrolls??{};
        const restoredId=history.selections?.[actor]??(history.actor===actor?history.selected:undefined);
        const folder=history.threads[actor]?.find(item=>item.id===restoredId)?.folder;
        if(folder)setOpenFolders({[folder]:true});
      }
    }catch{/* Storage is optional in preview. */}
    setRestored(true);
  },[]);

  useEffect(()=>{
    if(!restored)return;
    const save=()=>{
      try{sessionStorage.setItem(historyKey,JSON.stringify({actor,threads,folders,selections,scrolls:scrolls.current}));}
      catch{/* Continue with in-memory history. */}
    };
    save();
    window.addEventListener('pagehide',save);
    return ()=>window.removeEventListener('pagehide',save);
  },[restored,threads,folders,selections]);

  useEffect(()=>{
    if(!restored)return;
    const controller=new AbortController();
    void api('coach-access','GET',undefined,controller.signal).then(()=>{
      if(!controller.signal.aborted)setAccess(true);
    }).catch(()=>{
      if(!controller.signal.aborted)setError('پیش‌نمایش هنوز آماده نیست.');
    });
    return ()=>controller.abort();
  },[restored,accessRetry]);

  const lastTurn=thread?.turns.at(-1);
  useLayoutEffect(()=>{
    const pane=messagePane.current;
    if(!pane){activePane.current='';return;}
    const same=activePane.current===draftKey;
    if(!same)pane.scrollTop=scrolls.current[draftKey]??pane.scrollHeight;
    else if(seenTurnCount.current!==thread?.turns.length||pane.scrollHeight-pane.clientHeight-pane.scrollTop<240){
      pane.scrollTop=pane.scrollHeight;
    }
    activePane.current=draftKey;
    seenTurnCount.current=thread?.turns.length??0;
  },[draftKey,tab,thread?.turns.length,lastTurn?.reply]);

  useEffect(()=>{
    const sync=()=>{
      const hash=location.hash;
      if(hash==='#academy'){location.hash=academyHref('financial');return;}
      if((hash==='#academy/coach'||hash.startsWith('#academy/coach/'))){location.hash=hash.replace('#academy/coach','#coach');return;}
      if(hash==='#coach'||hash.startsWith('#coach/')){
        setLesson(coachLesson(hash));setTab('chat');setMobileOpen(false);
        if(hash!=='#coach')requestAnimationFrame(()=>questionInput.current?.focus({preventScroll:true}));
      }else if(hash.startsWith('#academy/')){
        if(!panelEnabled('learning')){history.replaceState(history.state,'',location.pathname+location.search);setTab('chat');return;}
        setLesson(undefined);setTab('learning');setMobileOpen(false);
      }
    };
    sync();window.addEventListener('hashchange',sync);
    return ()=>window.removeEventListener('hashchange',sync);
  },[]);

  function navigate(value:CoachTab,prepare?:()=>void,academyRoute=academyHref('financial')){
    if(!tabs.includes(value))return;
    if(panelSlots[value].surface==='account'){
      closeMenu();setMobileOpen(false);
      if(value==='billing'){setPlanOpen(true);planDialog.current?.showModal();}
      else if(value==='support'){setSupportOpen(true);supportDialog.current?.showModal();}
      return;
    }
    if(!isPagePanel(value))return;
    const leave=()=>{
      if(value==='learning')location.hash=academyRoute;
      else if(location.hash.startsWith('#academy')||location.hash.startsWith('#coach'))history.replaceState(history.state,'',location.pathname+location.search);
      setLesson(undefined);setCoachTarget(undefined);prepare?.();setTab(value);setMobileOpen(false);closeMenu();};
    if(tab==='assessment'&&value!=='assessment'&&assessmentExit.current)assessmentExit.current(leave);
    else leave();
  }

  function updateThreads(owner:Actor,change:(items:Thread[])=>Thread[]){
    setThreads(current=>({...current,[owner]:change(current[owner]??[])}));
  }

  function updateTurn(owner:Actor,id:string,turnId:string,patch:Partial<Turn>){
    updateThreads(owner,items=>items.map(item=>item.id===id?{
      ...item,turns:item.turns.map(turn=>turn.id===turnId?{...turn,...patch}:turn),
    }:item));
  }

  function selectThread(id?:string){
    const folder=actorThreads.find(item=>item.id===id)?.folder;
    if(folder){
      if(folderList.current)folderList.current.open=true;
      setOpenFolders(current=>({...current,[folder]:true}));
    }
    setSelections(current=>({...current,[actor]:id}));
    setError('');
  }

  function openThread(id?:string){
    navigate('chat',()=>selectThread(id));
  }

  function newThread(folder?:string){
    navigate('chat',()=>{
      if(!folder){
        delete freshThreadIds.current[actor];
        setDrafts(current=>({...current,[actor+':new']:''}));
        delete quickChoices.current[actor+':new'];
        selectThread();
        return;
      }
      const id=newId();
      updateThreads(actor,items=>[{id,folder,turns:[]},...items]);
      setOpenFolders(current=>({...current,[folder]:true}));
      selectThread(id);
    });
  }

  function setQuestion(value:string,quick?:string){
    setDrafts(current=>({...current,[draftKey]:value}));
    if(quick)quickChoices.current[draftKey]=quick;
    else delete quickChoices.current[draftKey];
  }

  function stopThread(id:string){
    pending.current.get(id)?.abort();
  }

  async function deliver(id:string,turn:Turn,controller:AbortController){
    const owner=actor;
    const correlation={client_message_id:turn.id,idempotency_key:turn.id};
    try{
      if(turn.tool){
        const result=await requestCoachTurn({question:turn.question,idempotency_key:turn.id,tool:turn.tool,
          lesson:turn.lesson,connected:turn.connected},'preview');
        if(!result)throw new Error('Empty structured reply');
        if(!controller.signal.aborted){
          updateTurn(owner,id,turn.id,{reply:result.reply,widgets:result.widgets});
          if(result.needs_snapshot)openOnboarding();
        }
        return;
      }
      await api('messages','POST',{...correlation,question:turn.question,quick:turn.quick,history:turn.history,connected:turn.connected??true},
        controller.signal);
      const response=await api('message-requests/live-result?'+new URLSearchParams(correlation),
        'GET',undefined,controller.signal) as {reply?:unknown;ui_cards?:unknown;cards?:{kind?:string}[]};
      if(typeof response.reply!=='string'||!response.reply.trim())throw new Error('Empty preview reply');
      const card=Array.isArray(response.cards)?response.cards[0]:undefined;
      const kind=card?.kind;
      if(!controller.signal.aborted)updateTurn(owner,id,turn.id,{
        reply:response.reply,cards:decodeChatUiCards(response.ui_cards),widgets:decodeCoachReply(response)?.widgets,proposal:decodeProposal(card),
        destination:kind==='assessment_result'?'assessment':kind==='action_plan'?'actions':undefined,
      });
      if(!controller.signal.aborted&&decodeCoachReply(response)?.widgets.some(widget=>widget.kind==='snapshot_delta'))
        window.dispatchEvent(new Event('coach-context-updated'));
      if(!controller.signal.aborted&&decodeCoachReply(response)?.needs_snapshot)openOnboarding();
    }catch(cause){
      updateTurn(owner,id,turn.id,{error:controller.signal.aborted?'ارسال متوقف شد.':failureLabel(cause)});
    }finally{
      pending.current.delete(id);
      setPendingIds(ids=>ids.filter(item=>item!==id));
    }
  }

  function submit(event:FormEvent,retry?:Turn){
    event.preventDefault();
    sendQuestion(question,quickChoices.current[draftKey],retry,false,!retry&&lesson?'lesson':undefined);
  }

  function sendQuestion(text:string,quick?:string,retry?:Turn,fresh=false,tool?:CoachTool){
    if(!access||(!retry&&!text.trim()))return;
    const active=fresh?undefined:thread;
    const id=fresh?newId():active?.id??(freshThreadIds.current[actor]??=newId());
    if(pending.current.has(id))return;
    const turn=retry??{id:newId(),question:text.trim(),cards:[],quick,connected,tool,lesson:tool==='lesson'?lesson:undefined,
      history:active?.turns.filter(item=>item.reply).slice(-10).map(item=>item.id)??[]};
    const controller=new AbortController();
    pending.current.set(id,controller);
    setPendingIds(ids=>[...ids,id]);
    if(retry)updateTurn(actor,id,turn.id,{error:undefined});
    else{
      updateThreads(actor,items=>active?items.map(item=>item.id===id?{...item,turns:[...item.turns,turn]}:item):
        [{id,turns:[turn]},...items]);
      setSelections(current=>({...current,[actor]:id}));
      if(fresh){setError('');navigate('chat');}
      else {setQuestion('');setLesson(undefined);}
    }
    void deliver(id,turn,controller);
  }

  function welcome(result:CoachReply){
    const id=thread?.id??newId();
    const turn:Turn={id:newId(),question:'',reply:result.reply,cards:[],widgets:result.widgets};
    updateThreads(actor,items=>thread?items.map(item=>item.id===id?{...item,turns:[...item.turns,turn]}:item):
      [{id,turns:[turn]},...items]);
    setSelections(current=>({...current,[actor]:id}));
    navigate('chat');
  }

  useLayoutEffect(()=>{
    const input=questionInput.current;
    if(!input)return;
    input.style.height='auto';
    input.style.height=input.scrollHeight+'px';
  },[question,tab,access,draftKey]);

  useEffect(()=>{
    if(selected===freshThreadIds.current[actor])delete freshThreadIds.current[actor];
  },[selected]);

  useEffect(()=>{
    if(!sending&&access&&tab==='chat')questionInput.current?.focus({preventScroll:true});
  },[sending,access,tab,selected]);

  function startEdit(kind:Edit['kind'],id='',value=''){
    setEdit({kind,id});setEditValue(value);setEditError('');
    closeMenu();editDialog.current?.showModal();
  }

  function saveEdit(event:FormEvent){
    event.preventDefault();
    if(!edit)return;
    const {id,kind}=edit;
    const value=editValue.trim();
    if(kind==='create-folder'||kind==='rename-folder'){
      if(!value||[...value].length>80){setEditError('نام پوشه را وارد کنید.');return;}
      if(value!==id&&actorFolders.includes(value)){setEditError('این نام پوشه از قبل وجود دارد.');return;}
      setFolders(current=>({...current,[actor]:kind==='create-folder'?[...actorFolders,value]:
        actorFolders.map(folder=>folder===id?value:folder)}));
      if(kind==='rename-folder')updateThreads(actor,items=>items.map(item=>item.folder===id?{...item,folder:value}:item));
      setOpenFolders(current=>({...current,[value]:true}));
    }else if(kind==='delete-folder'){
      setFolders(current=>({...current,[actor]:actorFolders.filter(folder=>folder!==id)}));
      updateThreads(actor,items=>items.map(item=>item.folder===id?{...item,folder:undefined}:item));
    }else if(kind==='rename-thread'){
      if(!value||[...value].length>120){setEditError('عنوان گفت‌وگو را وارد کنید.');return;}
      updateThreads(actor,items=>items.map(item=>item.id===id?{...item,title:value}:item));
    }else if(kind==='move-thread'){
      updateThreads(actor,items=>items.map(item=>item.id===id?{...item,folder:value||undefined}:item));
      if(value){
        if(folderList.current)folderList.current.open=true;
        setOpenFolders(current=>({...current,[value]:true}));
      }
    }else{
      stopThread(id);
      updateThreads(actor,items=>items.map(item=>item.id===id?{...item,deleted:true}:item));
      if(selected===id)openThread();
    }
    editDialog.current?.close();
  }

  function conversationRow(item:Thread){
    const title=threadTitle(item);
    return <div key={item.id} className="conversation-row">
      <button type="button" className={'nav-thread'+(selected===item.id?' is-current':'')}
        aria-current={selected===item.id?'page':undefined} onClick={()=>openThread(item.id)}>
        <span className="nav-thread-text">{title}</span>
      </button>
      <button type="button" className="conversation-more" aria-label={'گزینه‌های گفت‌وگوی '+title}
        aria-haspopup="menu" aria-expanded={menu?.kind==='thread'&&menu.id===item.id}
        onClick={event=>setMenu({kind:'thread',id:item.id,trigger:event.currentTarget})}>⋯</button>
    </div>;
  }

  return <main className={'history-shell product-shell preview-shell'+(sidebarCollapsed?' sidebar-collapsed':'')+(focus?' focus-mode':'')} dir="rtl">
    <aside id="preview-rail" className={'history-sidebar nav-rail'+(mobileOpen?' is-mobile-open':'')} aria-label="فهرست گفت‌وگوها">
      <button className="history-mobile-close" type="button" onClick={()=>setMobileOpen(false)} aria-label="بستن فهرست"><Icon name="collapse"/></button>
      <div className="rail-content">
        <div className="history-brand"><span className="advisor-mark" aria-hidden="true"><i/><i/><i/></span>
          <strong className="rail-label">دستیار هوشمند مالی</strong>
          <Button variant="outline" size="icon" className="rail-collapse" aria-label={sidebarCollapsed?'باز کردن سایدبار':'جمع کردن سایدبار'}
            title={sidebarCollapsed?'باز کردن سایدبار':'جمع کردن سایدبار'} aria-expanded={!sidebarCollapsed} onClick={toggleRail}>
            <Icon name={sidebarCollapsed?'menu':'collapse'}/></Button></div>
        <div className="history-actions">
          <button className="nav-new-chat" type="button" aria-label="گفت‌وگوی تازه" title="گفت‌وگوی تازه" onClick={()=>newThread()}><Icon name="plus"/><span className="rail-label">گفت‌وگوی تازه</span></button>
        </div>
        <div className="history-sidebar-scroll">
          <details ref={folderList} open className="conversation-folders">
            <summary className="nav-section-title">پوشه‌ها</summary>
            <button type="button" className="secondary" onClick={()=>startEdit('create-folder')}>+ پوشهٔ جدید</button>
            {actorFolders.map(folder=><div key={folder}>
              <div className="conversation-row folder-row">
                <button className="nav-thread" type="button" aria-expanded={Boolean(openFolders[folder])}
                  onClick={()=>setOpenFolders(current=>({...current,[folder]:!current[folder]}))}>
                  {openFolders[folder]?'▾':'◂'} {folder}
                </button>
                <button type="button" className="conversation-more" aria-label={'گزینه‌های پوشهٔ '+folder}
                  aria-haspopup="menu" aria-expanded={menu?.kind==='folder'&&menu.id===folder}
                  onClick={event=>setMenu({kind:'folder',id:folder,trigger:event.currentTarget})}>⋯</button>
              </div>
              {openFolders[folder]&&<div className="history-list folder-threads">
                {visibleThreads.filter(item=>item.folder===folder).map(conversationRow)}
              </div>}
            </div>)}
          </details>
          <details open className="history-list">
            <summary className="nav-section-title">گفت‌وگوهای شما</summary>
            {visibleThreads.length===0&&<p className="history-note">هنوز گفت‌وگویی ندارید.</p>}
            {visibleThreads.filter(item=>!item.folder).map(conversationRow)}
          </details>
        </div>
        <CoachNavigation tabs={tabs} active={planOpen?'billing':supportOpen?'support':tab} onNavigate={navigate} score={context?.score} learning={context?.learning} onCourseNavigate={href=>navigate('learning',undefined,href)}/>
      </div>
      <footer className="history-sidebar-bottom">
        <button type="button" className="account-trigger" aria-label="حساب کاربری" title="حساب کاربری" aria-haspopup="menu" aria-expanded={menu?.kind==='account'}
          onClick={event=>setMenu({kind:'account',id:actor,trigger:event.currentTarget})}><Icon name="account"/><span className="rail-label">حساب کاربری</span></button>
      </footer>
    </aside>
    {menu?.kind==='folder'&&<FolderMenu anchor={{folder:{name:menu.id},trigger:menu.trigger}}
      canCreate={Boolean(access)} onClose={closeMenu} onAction={action=>{
        if(action==='new')newThread(menu.id);
        else startEdit(action==='rename'?'rename-folder':'delete-folder',menu.id,menu.id);
      }}/>}
    {menu?.kind==='thread'&&(()=>{
      const item=visibleThreads.find(value=>value.id===menu.id);
      if(!item)return null;
      return <ChatMenu trigger={menu.trigger} label={'گزینه‌های گفت‌وگوی '+threadTitle(item)} onClose={closeMenu}>
        <button type="button" role="menuitem" onClick={()=>{updateThreads(actor,items=>items.map(value=>
          value.id===item.id?{...value,pinned:!value.pinned}:value));closeMenu();}}>{item.pinned?'برداشتن سنجاق':'سنجاق کردن'}</button>
        <button type="button" role="menuitem" onClick={()=>startEdit('rename-thread',item.id,threadTitle(item))}>تغییر نام</button>
        <button type="button" role="menuitem" onClick={()=>startEdit('move-thread',item.id,item.folder)}>انتقال به پوشه</button>
        <button type="button" role="menuitem" onClick={()=>{
          stopThread(item.id);
          updateThreads(actor,items=>items.map(value=>value.id===item.id?{...value,archived:true}:value));
          if(selected===item.id)openThread();
          closeMenu();
        }}>بایگانی</button>
        <button type="button" role="menuitem" onClick={()=>startEdit('delete-thread',item.id)}>حذف گفت‌وگو</button>
      </ChatMenu>;
    })()}
    {menu?.kind==='account'&&<ChatMenu trigger={menu.trigger} label="حساب کاربری" onClose={closeMenu}>
      <Button variant="ghost" role="menuitem" onClick={()=>navigate('billing')}>{coachTabs.billing}</Button>
      <Button variant="ghost" role="menuitem" onClick={()=>navigate('support')}>{coachTabs.support}</Button>
      <Button variant="ghost" className="focus-toggle" role="menuitemcheckbox" aria-checked={focus}
        onClick={()=>{closeMenu();setFocus(!focus);setMobileOpen(false);}}><Icon name="focus"/> حالت تمرکز</Button>
      <button type="button" role="menuitem" onClick={()=>{closeMenu();archiveDialog.current?.showModal();}}>گفت‌وگوهای بایگانی‌شده</button>
    </ChatMenu>}
    <ModalShell ref={archiveDialog} aria-label="گفت‌وگوهای بایگانی‌شده">
      <h2>گفت‌وگوهای بایگانی‌شده</h2>
      {actorThreads.filter(item=>item.archived&&!item.deleted).map(item=><p key={item.id}>{threadTitle(item)}{' '}
        <button type="button" onClick={()=>updateThreads(actor,items=>items.map(value=>
          value.id===item.id?{...value,archived:false}:value))}>بازگردانی</button></p>)}
      <form method="dialog"><button>بستن</button></form>
    </ModalShell>
    <UnifiedModal ref={planDialog} title="پلن و مصرف" onClose={()=>setPlanOpen(false)}>
      {planOpen&&access&&<BillingPanel csrf="preview"/>}
    </UnifiedModal>
    <UnifiedModal ref={supportDialog} title="پشتیبانی" onClose={()=>setSupportOpen(false)}>
      {supportOpen&&access&&<SupportPanel csrf="preview"/>}
    </UnifiedModal>
    <ModalShell ref={editDialog} aria-labelledby="preview-edit-title" onClose={()=>setEdit(undefined)}>
      {edit&&<form onSubmit={saveEdit}>
        <h2 id="preview-edit-title">{{'create-folder':'پوشهٔ جدید','rename-folder':'تغییر نام پوشه','delete-folder':'حذف پوشه',
          'rename-thread':'تغییر نام گفت‌وگو','delete-thread':'حذف گفت‌وگو','move-thread':'انتقال به پوشه'}[edit.kind]}</h2>
        {edit.kind==='delete-folder'?<p>با حذف پوشه، گفت‌وگوهای آن به فهرست اصلی منتقل می‌شوند.</p>:
          edit.kind==='delete-thread'?<p>گفت‌وگو از فهرست پنهان می‌شود.</p>:
          edit.kind==='move-thread'?<select aria-label="پوشهٔ مقصد" value={editValue} onChange={event=>setEditValue(event.target.value)}>
            <option value="">بدون پوشه</option>
            {actorFolders.map(folder=><option key={folder}>{folder}</option>)}
          </select>:<input aria-label={edit.kind==='rename-thread'?'عنوان گفت‌وگو':'نام پوشه'}
            autoFocus maxLength={edit.kind==='rename-thread'?120:80} value={editValue}
            onChange={event=>setEditValue(event.target.value)}/>}
        {editError&&<p role="alert">{editError}</p>}
        <footer className="modal-actions">
          <button type="submit">{edit.kind.startsWith('delete')?'حذف':edit.kind==='move-thread'?'انتقال':'ذخیره'}</button>
          <button type="button" className="modal-dismiss" onClick={()=>editDialog.current?.close()}>انصراف</button>
        </footer>
      </form>}
    </ModalShell>
    {mobileOpen&&<button type="button" className="history-mobile-scrim" aria-label="بستن فهرست" onClick={()=>setMobileOpen(false)}/>}
    <section className="history-main">
      <header className="history-heading workspace-heading">
        <Button variant="outline" size="icon" className="history-mobile-toggle" aria-controls="preview-rail" aria-expanded={mobileOpen}
          aria-label="فهرست گفت‌وگوها و حساب کاربری" onClick={()=>setMobileOpen(value=>!value)}><Icon name={mobileOpen?'collapse':'menu'}/></Button>
        <CoachContextStrip context={context} onNavigate={navigate} onOnboarding={access?openOnboarding:undefined}/>
      </header>
      {error&&<p className="history-feedback" role="alert">{error}{!access&&<button type="button"
        onClick={()=>{setError('');setAccessRetry(value=>value+1);}}>تلاش مجدد</button>}</p>}
      {access&&<section id={'coach-panel-'+tab} className={tab==='chat'?'coach-chat-panel':'coach-scroll'} key={actor+'-'+tab+(tab==='actions'?revision:'')}>
        {tab==='chat'?<>
          <div ref={messagePane} className="history-message-pane" role="log" aria-label="پیام‌های گفت‌وگو"
            onScroll={event=>{scrolls.current[draftKey]=event.currentTarget.scrollTop;}}>
            <div className="history-messages">
              {!thread?.turns.length&&<ChatWelcome context={connected?context:undefined} onPrompt={setQuestion} onOnboarding={openOnboarding}/>}
              {thread?.turns.map(turn=><div className="message-set" key={turn.id}>
                {turn.question&&<div className="message-with-copy message-with-copy--user">
                  <article className="history-user"><p dir="auto"><BidiText text={turn.question}/></p></article>
                  <CopyMessage text={turn.question}/>
                </div>}
                {turn.reply?<div className="message-with-copy message-with-copy--assistant">
                  <article className="history-answer"><p dir="auto"><BidiText text={turn.reply}/></p>
                    <CoachWidgets widgets={turn.widgets??[]} onNavigate={navigate} csrf="preview"/>
                    <ChatUiCards cards={turn.cards} onNavigate={navigate} csrf="preview" onAdd={()=>setRevision(value=>value+1)}/>
                    {turn.proposal&&selected&&<ProfileProposal proposal={turn.proposal}
                      onDismiss={()=>{
                        if(turn.proposal)updateTurn(actor,selected,turn.id,{proposal:{...turn.proposal,dismissed:true}});
                      }}
                      onSaved={()=>{
                        if(turn.proposal)updateTurn(actor,selected,turn.id,{proposal:{...turn.proposal,saved:true}});
                      }}/>}
                    {turn.destination&&<button type="button" className="secondary"
                      onClick={()=>navigate(turn.destination!)}>{coachTabs[turn.destination]}</button>}
                  </article>
                  <CopyMessage text={turn.reply}/>
                </div>:turn===lastTurn&&sending?<p role="status">در حال بررسی پرسش…</p>:
                  turn===lastTurn&&<p role="status">{turn.error??'پاسخ این پیام هنوز دریافت نشده است.'}{' '}
                    <button type="button" className="secondary" onClick={event=>submit(event,turn)}>تلاش مجدد</button>
                  </p>}
              </div>)}
              <ChatAssessmentCard key={chatAssessmentPack??'recommended'} csrf="preview" requestedPack={chatAssessmentPack}
                onOpen={pack=>navigate('assessment',()=>setCoachTarget(pack))} onComplete={()=>setRevision(value=>value+1)}/>
            </div>
          </div>
          <form className="history-compose" onSubmit={submit}>
            <CoachQuickActions disabled={sending} onPick={(tool,title)=>{
              if(tool==='record'){setQuestion('درآمدم شد ');questionInput.current?.focus();}
              else sendQuestion(title,undefined,undefined,false,tool);
            }}/>
            {lesson&&<div className="composer-meta"><span className="coach-chip">زمینهٔ گفت‌وگو: درس یا دورهٔ انتخاب‌شده</span></div>}
            <div className="composer-meta"><label className="coach-chip profile-connection">
              <input type="checkbox" checked={connected} onChange={event=>setConnected(event.target.checked)}/>
              متصل به پروندهٔ مالی من
            </label></div>
            <div className="composer">
            <textarea ref={questionInput} rows={2} className="preview-question" aria-label="پرسش مالی"
              placeholder="پرسش خود را بنویسید…" value={question} disabled={sending}
              onKeyDown={sendOnEnter} onChange={event=>setQuestion(event.target.value)} maxLength={2000}/>
            {sending&&selected?<button type="button" className="secondary" onClick={()=>stopThread(selected)}>توقف ارسال</button>:
              <button className="primary" type="submit" disabled={!question.trim()}>ارسال پرسش</button>}
          </div></form>
        </>:<div className="coach-panel"><CoachPanel section={tab} csrf="preview" exitGuard={assessmentExit}
          hasAssessment={context?.hasAssessment} target={coachTarget}
          onChatAssessment={pack=>navigate('chat',()=>setChatAssessmentPack(pack))} onLessonLink={link=>navigate(link.section,()=>setCoachTarget(link.code))}/></div>}
      </section>}
      {access&&<OnboardingWizard csrf="preview" auto={tab==='chat'&&context?.hasSnapshot===false} dialogRef={onboarding} onComplete={welcome}/>}
      <CoachNavigation mobile tabs={tabs} active={planOpen?'billing':supportOpen?'support':tab} onNavigate={navigate}
        onOpenMore={()=>setMobileOpen(value=>!value)} drawerId="preview-rail" drawerOpen={mobileOpen}/>
    </section>
  </main>;
}
