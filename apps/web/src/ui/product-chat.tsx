'use client';
import {useCallback,useEffect,useLayoutEffect,useRef,useState,Fragment,type FormEvent} from 'react';
import {Button} from '../components/ui/button';
import {PanelRight,Minimize2} from 'lucide-react';
import {CoachQuickActions,CoachWidgets,OnboardingWizard,coachLesson,requestCoachTurn,recoverCoachTurn,cancelCoachTurn,readCoachHistory,type CoachReply,type CoachTool} from './cleo';
import {Icon,ShellProgress,academyHref,useShellRail} from './shell-icons';
import Link from 'next/link';
import {api,decodeCoachCards,conversations,createConversation,newCreate,updateConversationSidebar,softDeleteConversation,cancelMessage,dailyQuota,messages,newSend,sendMessage,recoverStatus,recoverLiveResult,recoverEngineStatus,recoverRetrievedSources,HistoryFailure,retryHistoryRead,
  failureLabel,CHAT_CONNECTION_MESSAGE,historyErrorCode,type ChatErrorCode,mergeUnique,folders,updateFolder,type Folder,type ConversationSidebar,type ConversationView,type SidebarMutation,type MessageView,
  type AnswerView,type DailyQuota,type HistoryStatus,type EngineStatus,type RetrievedSources,type StagingLiveResult} from '../history/client';
import type {Answer,Citation} from '../mock/transport';
import {verifiedSourceUrl,verifiedSourceLocatorLabel,verifiedSourceTypeLabel} from './source-locator';
import {sourceCredits,confidenceLabel} from './source-metadata';
import RetrievedSourcesPanel from './retrieved-sources-panel';
import ActiveSessions,{type ActiveSessionsHandle} from './active-sessions';
import SupportContent from './support-content';
import {BillingPanel,BillingUsageSummary,BillingUsagePopover} from './billing-panel';
import {UnifiedModal} from './unified-modal';
import ModalShell from './modal-shell';
import {CopyMessage,FolderMenu,sendOnEnter} from './chat-controls';
import {AnswerMarkdown} from './answer-markdown';
import {BidiText,ChatUiCards,CoachCards,CoachPanel,CoachNavigation,CoachContextStrip,ChatWelcome,useCoachContext,coachTabs,type AssessmentExitGuard,type CoachTab} from './coach-panels';
import type {CoachAccess} from './admin-panels';
import {ChatAssessmentCard} from './assessment-hub-panel';
import {availablePanels,panelSections,panelEnabled,panelSlots,isPagePanel,type PagePanel,type FeaturedAssessment} from './panel-slots';
import {readResponseDisplaySettings,responseSeconds,responseWaitingLabel,trackResponseWaiting,
  type ResponseDisplaySettings,type WaitingStageSeconds} from './response-display';
import {OwnerFence} from './owner-fence';
import {isVerifiedLiveAnswer,liveTechnicalFailureLabel,NO_ANSWER_MESSAGE,productOutcomeLabel} from './answer-visibility';
import {blockedCapability,decodeRuntimeCapability,type RuntimeCapability} from './runtime-capability';
import {readCheckpoints,retainCheckpoint,forgetCheckpoint,forgetCheckpoints,statusCorrelators,newAttemptCheckpoint,
  readCoachCheckpoints,retainCoachCheckpoint,forgetCoachCheckpoint,forgetCoachCheckpoints,
  type AttemptCheckpoint} from './attempt-checkpoints';

type ListData={items:ConversationView[];next:string|null;more:boolean};
type ThreadData={items:MessageView[];answers:AnswerView[];liveAnswers:Record<string,StagingLiveResult>;coachAnswers:Record<string,CoachReply>;next:string|null;more:boolean};
type PendingCoach={key:string;viewId:string;question:string;after:string|null;started:number;
  controller:AbortController;stopping:boolean};
type FolderMenuAnchor={folder:Folder;trigger:HTMLButtonElement};
const isChatConnectionFailure=(error:unknown)=>error instanceof HistoryFailure&&
  (error.reason==='offline'||error.reason==='timeout'||error.reason==='unavailable'||
    (error.reason==='unknown'&&error.status===0));


type Attempt= {record:AttemptCheckpoint;viewId:string;question:string|null;phase:HistoryStatus|'sending'|'transport_unknown'|'invalid_answer'|'status_error';
  retry?:boolean;observationExpired?:boolean;sendFailure?:HistoryFailure;
  attemptId:string|null;messageId:string|null;answer:Answer|null;confirmed:boolean;
  engine:EngineStatus|null;engineUnavailable:boolean;
  sources:RetrievedSources|null;sourcesUnavailable:boolean;live?:StagingLiveResult;responseMs?:number};
const isTerminal=(phase:Attempt['phase'])=>
  ['answer_committed','invalid_answer','failed','cancelled'].includes(phase);
function phaseLabel(attempt:Attempt):string {
  switch(attempt.phase){
    case 'sending':return 'در حال ثبت پرسش…';
    case 'persisted':return 'پرسش ثبت شد؛ در انتظار شروع Attempt.';
    case 'attempt_pending':return 'در حال پردازش؛ وضعیت از API دریافت شده است.';
    case 'attempt_unknown':return 'نتیجهٔ Attempt نامعلوم است؛ ارسال مجدد انجام نمی‌شود.';
    case 'not_found':return 'هنوز رسیدی پیدا نشده؛ نتیجهٔ ارسال نامعلوم است.';
    case 'failed':return 'پردازش با خطای فنی پایان یافته است.';
    case 'cancelled':return 'لغو پردازش توسط سرور ثبت شده است.';
    case 'invalid_answer':return 'پاسخ نمونه یا تأییدنشده دریافت شده؛ در محصول نمایش داده نمی‌شود.';
    case 'answer_committed':return 'پاسخ تأییدشدهٔ همین Attempt دریافت شد.';
    case 'status_error':return 'خواندن وضعیت ناموفق بود؛ نتیجه نامعلوم است.';
    default:return 'ارتباط قطع شد؛ نتیجه نامعلوم است. فقط وضعیت پیگیری می‌شود.';
  }
}
function engineLabel(s:EngineStatus):string{
  switch(s.state){
    case 'NOT_STARTED':return 'اجرای فنی هنوز آغاز نشده است.';
    case 'NOT_RECORDED':return 'وضعیت فنی برای این Attempt ثبت نشده است.';
    case 'QUEUED':return 'در صف پردازش فنی بدون تولید پاسخ.';
    case 'RUNNING':return 'بازیابی شواهد در حال اجراست؛ تولید پاسخ غیرفعال است.';
    case 'CONTEXT_READY':return 'بازیابی شواهد کامل شد؛ تولید پاسخ انجام نشده است.';
    case 'FAILED':return 'پردازش فنی بدون تولید پاسخ با خطا پایان یافت.';
    default:return 'نتیجهٔ اجرای فنی نامعلوم است؛ ارسال مجدد انجام نمی‌شود.';
  }
}
function CitationView({citation}:{citation:Citation}){
  const s=citation.source;
  const href=verifiedSourceUrl(s);
  const locatorLabel=verifiedSourceLocatorLabel(s);
  const sourceTypeLabel=verifiedSourceTypeLabel(s);
  const credits=sourceCredits(s);
  return <li className="product-citation">
    {sourceTypeLabel&&<span>نوع منبع: {sourceTypeLabel}</span>}
    <span>شناسهٔ منبع: <code dir="ltr">{s.source_id??'ثبت نشده'}</code></span>
    {s.display_title&&s.display_title_origin!=='SYNTHETIC'&&
      <span>عنوان: {s.display_title}</span>}
    {credits.map(c=><span key={c.role}>{c.label}: {c.name}</span>)}
    {s.attribution_status!=='verified'&&<span className="history-note">انتساب این منبع تأیید نشده است.</span>}
    <span>شناسهٔ استناد: <code dir="ltr">{citation.citation_id}</code></span>
    <span>نقل‌قول مستقیم منبع: در این قرارداد ارائه نشده است.</span>
    {locatorLabel&&<span data-testid="verified-source-locator">{locatorLabel}</span>}
    {href?<a href={href} target="_blank" rel="noopener noreferrer">بازکردن پیوند معتبر منبع</a>
      :<span className="history-note">این نشانگر آدرس وب تأییدشده ندارد؛ امکان بازکردن پیوند وجود ندارد.</span>}
    <span className="history-note">دلیل انتخاب این منبع در قرارداد فعلی ارائه نشده است.</span>
  </li>;
}
function AnswerPanel({answer,showCitations}:{answer:Answer;showCitations:boolean}){
  if(!isVerifiedLiveAnswer(answer))return <p role="status" className="history-note">
    پاسخ نمونه یا تأییدنشده از API دریافت شده و عمداً نمایش داده نمی‌شود.
  </p>;
  return <div className="product-answer" data-testid={'answer-'+answer.answer_id}>
    {answer.answer_text&&<AnswerMarkdown text={answer.answer_text}/>}
    {productOutcomeLabel(answer)&&<p role="status" className="history-note">{productOutcomeLabel(answer)}</p>}
    <p className="history-note" data-testid="answer-confidence">{confidenceLabel(answer)}</p>
    {showCitations&&answer.claims.length>0&&<section aria-label="شواهد این پاسخ" className="product-evidence">
      <h2>شواهد همین پاسخ</h2>
      {answer.claims.map(claim=><div key={claim.claim_id} className="product-claim">
        <p>{claim.text}</p>
        <ul>{answer.citations.filter(c=>claim.citation_ids.includes(c.citation_id))
          .map(c=><CitationView key={c.citation_id} citation={c}/>)}</ul>
      </div>)}
    </section>}
    <p className="history-note">شناسهٔ پاسخ: <code>{answer.answer_id}</code></p>
  </div>;
}

function ResponseWaiting({started,stageSeconds}:{started:number;stageSeconds:WaitingStageSeconds}){
  const [label,setLabel]=useState(()=>responseWaitingLabel(Date.now()-started,stageSeconds));
  useEffect(()=>trackResponseWaiting(started,stageSeconds,setLabel),[started,stageSeconds]);
  return <p className="flex items-center gap-2 text-sm text-muted" dir="rtl" role="status" aria-atomic="true">
    <span aria-hidden="true" className="size-3.5 shrink-0 rounded-full border-2 border-primary/20 border-t-primary motion-safe:animate-spin"/>{label}
  </p>;
}

function QuoteDisclosure({claims}:{claims:StagingLiveResult['claims']}){
  const disclosure=useRef<HTMLDetailsElement>(null);
  useEffect(()=>{
    const outside=(event:PointerEvent)=>{
      const box=disclosure.current;
      if(box?.open&&event.target instanceof Node&&!box.contains(event.target))box.open=false;
    };
    const escape=(event:KeyboardEvent)=>{
      const box=disclosure.current;
      if(event.key==='Escape'&&box?.open)box.open=false;
    };
    document.addEventListener('pointerdown',outside,true);
    document.addEventListener('keydown',escape);
    return ()=>{
      document.removeEventListener('pointerdown',outside,true);
      document.removeEventListener('keydown',escape);
    };
  },[]);
  return <details ref={disclosure}>
    <summary>مشاهده منابع و نقل‌قول‌ها</summary>
    {claims.map((claim,index)=><blockquote key={index}>{claim.quote}</blockquote>)}
  </details>;
}

type CardControls={csrf?:string;onAdd?:()=>void;onNavigate?:(tab:CoachTab)=>void};

function LiveAnswer({result,onRetry,responseMs,responseDisplay,onNavigate,onAdd,csrf}:{result:StagingLiveResult;onRetry?:()=>void;
  responseMs?:number;responseDisplay:ResponseDisplaySettings}&CardControls){
  if(result.state==='CANCELLED')return <p role="status" className="history-note">ارسال توسط شما متوقف شد.</p>;
  if(result.state==='REVIEW_REQUIRED'||result.state==='UNKNOWN')return <section
    role="status" className="history-answer live-technical-error" data-testid="live-technical-error"
    data-error-code={result.error_code??(result.state==='REVIEW_REQUIRED'?'UNUSABLE_RESPONSE':
      result.failure==='TIMEOUT'?'TIMEOUT':'TEMPORARY_UNAVAILABLE')}>
    <p>{liveTechnicalFailureLabel(result.failure??
      (result.state==='REVIEW_REQUIRED'?'NO_USABLE_RESPONSE':'TECHNICAL_ERROR'))}</p>
    {onRetry&&<button type="button" className="secondary" onClick={onRetry}>تلاش مجدد</button>}
  </section>;
  function renderCard(payload:string){
    if(!onNavigate)return null;
    try{
      const cards=decodeCoachCards([JSON.parse(payload)]);
      return cards.length?<CoachCards cards={cards} onNavigate={onNavigate}/>:null;
    }catch{return null;}
  }
  const reply=result.outcome==='NO_ANSWER'?NO_ANSWER_MESSAGE:
    result.reply ?? result.answer_markdown ?? result.claims.map(claim=>claim.text.trim()).join('\n');
  return <div className="message-with-copy message-with-copy--assistant"><section className="history-answer live-answer" data-testid="arvan-live-result">
    {result.outcome==='CONVERSATIONAL'||result.outcome==='CLARIFICATION'
      ?<AnswerMarkdown text={result.reply ?? ''} renderCard={renderCard}/>:
      result.outcome==='NO_ANSWER'?<p data-testid="live-no-answer" className="live-source-notice" data-error-code="NOT_IN_SOURCES">{NO_ANSWER_MESSAGE}</p>:<>
      <AnswerMarkdown text={result.answer_markdown ?? result.claims.map(claim=>claim.text.trim()).join('\n')} renderCard={renderCard}/>
      {responseDisplay.showCitations&&<QuoteDisclosure claims={result.claims}/>}
    </>}

    {result.ui_cards?.length?<ChatUiCards cards={result.ui_cards} onNavigate={onNavigate} onAdd={onAdd} csrf={csrf}/>:null}
    {onNavigate&&result.cards?.length?<CoachCards cards={result.cards} onNavigate={onNavigate}/>:null}
    {responseDisplay.showDuration&&responseMs!==undefined&&<time className="response-timer"
      data-testid="response-duration">{responseSeconds(responseMs)}</time>}
  </section>{reply&&<CopyMessage text={reply}/>}</div>;
}

function LiveProgress({attempt,onRetry,responseDisplay,...cardControls}:{attempt:Attempt;onRetry?:()=>void;responseDisplay:ResponseDisplaySettings}&CardControls){
  if(attempt.live&&attempt.live.state!=='PENDING')return <LiveAnswer responseDisplay={responseDisplay} result={attempt.live}
    onRetry={onRetry} responseMs={attempt.responseMs} {...cardControls}/>;
  if(attempt.phase==='cancelled')return <p role="status" className="history-note">ارسال توسط شما متوقف شد.</p>;
  if(isTerminal(attempt.phase))
    return <LiveAnswer responseDisplay={responseDisplay} result={{state:'UNKNOWN',outcome:null,claims:[],failure:'TECHNICAL_ERROR'}} onRetry={onRetry}/>;
  if(attempt.sendFailure)return <p role="status" className="history-note" dir="rtl"
    data-error-code={historyErrorCode(attempt.sendFailure)}>{failureLabel(attempt.sendFailure)} وضعیت همین پرسش پیگیری می‌شود.</p>;
  if(attempt.observationExpired)return <p role="status" className="history-note" dir="rtl"
    data-testid="history-observation-expired">زمان انتظار در مرورگر طولانی شده است؛ نتیجهٔ نهایی هنوز مشخص نیست. وضعیت همین پرسش پیگیری می‌شود.</p>;
  if(attempt.phase==='status_error')
    return <p role="status" className="history-note" dir="rtl">{phaseLabel(attempt)}</p>;
  return <ResponseWaiting key={attempt.record.created_at} started={attempt.record.created_at} stageSeconds={responseDisplay.stageSeconds}/>;
}

// Storage access is optional. Sending requires checkpoint persistence first.
function sessionStore():Storage|null{
  try{return window.sessionStorage;}catch{return null;}
}
const settingsTabs={
  sessions:'نشست‌های فعال',usage:'مصرف',archive:'آرشیو',
} as const;
type SettingsTab=keyof typeof settingsTabs;

export default function ProductChat({logoutCsrf,recoverExpiredSession=false,accountName,initialSupport=false,responseDisplay=readResponseDisplaySettings()}:{
  logoutCsrf?:string;recoverExpiredSession?:boolean;accountName?:string;initialSupport?:boolean;responseDisplay?:ResponseDisplaySettings;
}){
  const [actionsRevision,setActionsRevision]=useState(0);
  const assessmentExit=useRef<AssessmentExitGuard['current']>(null);
  const [coachTarget,setCoachTarget]=useState<string>();
  const [assessmentNavigation,setAssessmentNavigation]=useState(0);
  const [chatAssessmentPack,setChatAssessmentPack]=useState<string>();
  const [assessmentRevision,setAssessmentRevision]=useState(0);
  const [coachTab,setCoachTab]=useState<PagePanel>('chat');
  const [coachAccess,setCoachAccess]=useState<{session:string;access:CoachAccess}|null>(null);
  const [visitedTabs,setVisitedTabs]=useState<ReadonlySet<CoachTab>>(new Set(['chat']));
  const [list,setList]=useState<ListData>({items:[],next:null,more:false});
  const [listState,setListState]=useState<'loading'|'ready'|'error'|'unauthorized'>('loading');
  const [sessionInvalidated,setSessionInvalidated]=useState(false);
  const [selected,setSelected]=useState<string>('draft:new');
  const selectedRef=useRef(selected);
  useLayoutEffect(()=>{selectedRef.current=selected;},[selected]);
  const [drafts,setDrafts]=useState<Record<string,string>>({});
  const [conversationSidebar,setConversationSidebar]=useState<Record<string,ConversationSidebar>>({});
  const [threads,setThreads]=useState<Record<string,ThreadData>>({});
  const [attempts,setAttempts]=useState<Record<string,Attempt>>({});
  const busy=Object.values(attempts).some(attempt=>attempt.viewId===selected&&attempt.phase==='sending');
  const [error,setError]=useState('');
  const [errorCode,setErrorCode]=useState<ChatErrorCode>();
  const [listWarning,setListWarning]=useState(false);
  const [threadWarning,setThreadWarning]=useState<string|null>(null);
  const [connectionFailures,setConnectionFailures]=useState<ReadonlySet<string>>(new Set());
  const setConnectionFailure=useCallback((request:string,failed:boolean)=>{
    setConnectionFailures(current=>{
      if(current.has(request)===failed)return current;
      const next=new Set(current);
      if(failed)next.add(request);else next.delete(request);
      return next;
    });
  },[]);
  const composerInput=useRef<HTMLTextAreaElement>(null);
  const restoreComposer=useRef(false);
  const [quota,setQuota]=useState<DailyQuota|null>(null);
  const [mobileOpen,setMobileOpen]=useState(false);
  const {sidebarCollapsed,toggleRail,focus,setFocus}=useShellRail();
  const [narrowShell,setNarrowShell]=useState(false);
  useEffect(()=>{
    const media=window.matchMedia('(max-width: 1024px)');
    const sync=()=>{setNarrowShell(media.matches);if(!media.matches)setMobileOpen(false);};
    sync();
    media.addEventListener('change',sync);
    return ()=>media.removeEventListener('change',sync);
  },[]);
  const drawerShell=focus||narrowShell;
  const railOpen=drawerShell?mobileOpen:!sidebarCollapsed;
  function toggleSidebar(){
    if(drawerShell)setMobileOpen(value=>!value);
    else toggleRail();
  }
  const [conversationListOpen,setConversationListOpen]=useState(true);
  const [conversationMenu,setConversationMenu]=useState<{
    conversation:ConversationView;trigger:HTMLButtonElement;x:number;y:number;
  }|null>(null);
  const menuPanel=useRef<HTMLDivElement>(null);
  const [folderList,setFolderList]=useState<Folder[]>([]);
  const [folderMenu,setFolderMenu]=useState<FolderMenuAnchor|null>(null);
  const closeFolderMenu=useCallback(()=>setFolderMenu(null),[]);
  const [folderPages,setFolderPages]=useState<Record<string,ListData>>({});
  const [openFolders,setOpenFolders]=useState<Record<string,boolean>>({});
  const folderReads=useRef(new Map<string,number>());
  const folderListRead=useRef(0);
  const folderDialog=useRef<HTMLDialogElement>(null);
  const moveDialog=useRef<HTMLDialogElement>(null);
  const [folderEdit,setFolderEdit]=useState<{action:'create'|'rename'|'delete';id:string;name:string}>(
    {action:'create',id:'',name:''});
  const [folderError,setFolderError]=useState('');
  const [moveTarget,setMoveTarget]=useState<ConversationView|null>(null);
  const [moveFolder,setMoveFolder]=useState('');
  const [archive,setArchive]=useState<ListData>({items:[],next:null,more:false});
  const [archiveState,setArchiveState]=useState<'loading'|'ready'|'error'>('loading');
  const archiveEpoch=useRef(0);
  const settingsDialog=useRef<HTMLDialogElement>(null);
  const supportDialog=useRef<HTMLDialogElement>(null);
  const [supportOpen,setSupportOpen]=useState(false);
  const [planOpen,setPlanOpen]=useState(false);
  const [billingTitle,setBillingTitle]=useState('');
  useEffect(()=>{
    if(initialSupport&&!supportDialog.current?.open){setSupportOpen(true);supportDialog.current?.showModal();}
  },[initialSupport]);
  const planDialog=useRef<HTMLDialogElement>(null);
  const profileDialog=useRef<HTMLDialogElement>(null);
  const personalDialog=useRef<HTMLDialogElement>(null);
  const [settingsTab,setSettingsTab]=useState<SettingsTab>('archive');
  const [largerText,setLargerText]=useState(false);
  const displayName=accountName??'حساب کاربری';
  const avatar=accountName?Array.from(accountName)[0]?.toLocaleUpperCase():'ح';
  const sessionsDialog=useRef<ActiveSessionsHandle>(null);
  const accountTrigger=useRef<HTMLButtonElement>(null);
  const accountPanel=useRef<HTMLDivElement>(null);
  const [accountMenu,setAccountMenu]=useState<{right:number;bottom:number}|null>(null);
  useEffect(()=>{
    if(!accountMenu)return;
    accountPanel.current?.querySelector('button')?.focus({preventScroll:true});
    const dismiss=(event:PointerEvent)=>{
      if(event.target instanceof Node&&(accountPanel.current?.contains(event.target)||
         accountTrigger.current?.contains(event.target)))return;
      setAccountMenu(null);
    };
    const resize=()=>setAccountMenu(null);
    const escape=(event:KeyboardEvent)=>{
      if(event.key!=='Escape')return;
      event.preventDefault();
      accountTrigger.current?.focus({preventScroll:true});
      setAccountMenu(null);
    };
    document.addEventListener('pointerdown',dismiss,true);
    document.addEventListener('keydown',escape);
    window.addEventListener('resize',resize);
    return ()=>{
      document.removeEventListener('pointerdown',dismiss,true);
      document.removeEventListener('keydown',escape);
      window.removeEventListener('resize',resize);
    };
  },[accountMenu]);
  const [sidebarBusy,setSidebarBusy]=useState(false);
  const sidebarMutation=useRef(false);
  const renameDialog=useRef<HTMLDialogElement>(null);
  const [renameTarget,setRenameTarget]=useState<ConversationView|null>(null);
  const [renameTitle,setRenameTitle]=useState('');
  const longPressTimer=useRef<number|undefined>(undefined);
  const suppressRowClick=useRef<HTMLButtonElement>(null);
  const cancelLongPress=useCallback(()=>{
    window.clearTimeout(longPressTimer.current);
    longPressTimer.current=undefined;
  },[]);
  useEffect(()=>cancelLongPress,[cancelLongPress]);
  useEffect(()=>{
    if(!conversationMenu)return;
    menuPanel.current?.querySelector('button')?.focus({preventScroll:true});
    function dismissOutside(event:PointerEvent){
      if(event.target instanceof Node&&menuPanel.current?.contains(event.target))return;
      setConversationMenu(null);
    }
    function dismissOnScroll(){setConversationMenu(null);}
    document.addEventListener('pointerdown',dismissOutside,true);
    window.addEventListener('scroll',dismissOnScroll,true);
    window.addEventListener('resize',dismissOnScroll);
    return ()=>{
      document.removeEventListener('pointerdown',dismissOutside,true);
      window.removeEventListener('scroll',dismissOnScroll,true);
      window.removeEventListener('resize',dismissOnScroll);
    };
  },[conversationMenu]);
  const logoutDialog=useRef<HTMLDialogElement>(null);
  const messageLog=useRef<HTMLDivElement>(null);
  const scrollPositions=useRef(new Map<string,number>());
  const rememberedScroll=useRef<{id:string;top:number;count:number}|null>(null);
  const restoredPane=useRef<HTMLDivElement|null>(null);
  const folderCreate=useRef(false);
  const nearBottom=useRef(true);
  const jumpOnSend=useRef(false);
  const seenReplies=useRef(new Set<string>());
  const deleteDialog=useRef<HTMLDialogElement>(null);
  const [deleteTarget,setDeleteTarget]=useState<ConversationView|null>(null);
  const [deleting,setDeleting]=useState(false);
  const deletedThreads=useRef(new Set<string>());
  const initialSelection=useRef(true);
  useLayoutEffect(()=>{
    if(initialSelection.current)return;
    const url=new URL(window.location.href);
    if(selected.startsWith('draft:'))url.searchParams.delete('chat');
    else url.searchParams.set('chat',selected);
    window.history.replaceState(window.history.state,'',url);
  },[selected]);
  const paged=useRef(false);
  const [runtimeCapability,setRuntimeCapability]=useState<RuntimeCapability>(blockedCapability());
  const [capabilityState,setCapabilityState]=useState<'loading'|'ready'|'unavailable'>('loading');
  const liveMode=capabilityState==='ready'&&runtimeCapability.send_mode==='LIVE_DISPATCH';
  const canSend=capabilityState==='ready'&&runtimeCapability.send_mode!=='DISABLED';
  useEffect(()=>{
    if(!restoreComposer.current||busy||coachPending.current.has(selected)||listState!=='ready'||!canSend)return;
    restoreComposer.current=false;
    composerInput.current?.focus({preventScroll:true});
  },[busy,listState,canSend,selected]);
  const lost=useRef(false);
  // Never mix a former account's in-flight History with a new owner's page.
  const ownerFence=useRef(new OwnerFence());
  const controllers=useRef(new Map<string,AbortController>());
  const stopping=useRef(new Map<string,Promise<void>>());
  const cancelled=useRef(new Set<string>());
  const [locallyStoppedMessages,setLocallyStoppedMessages]=useState<ReadonlySet<string>>(new Set());
  const [stopNotice,setStopNotice]=useState(false);
  useEffect(()=>{
    const active=controllers.current;
    return ()=>{for(const controller of active.values())controller.abort();};
  },[]);
  const polling=useRef(new Set<string>());
  const attemptsRef=useRef(attempts);
  const threadEpochs=useRef<Record<string,number>>({});
  const listEpoch=useRef(0);
  // Monotonic privacy generation: any in-flight History/Attempt GET from
  // before a 503/401 owner revalidation must never update a newer view.
  const privacyEpoch=useRef(0);
  const restoreQueue=useRef<AttemptCheckpoint[]>([]);
  useEffect(()=>{attemptsRef.current=attempts},[attempts]);
  useEffect(()=>{
    const storage=sessionStore();
    if(!storage)return;
    for(const attempt of Object.values(attempts)){
      if(attempt.live?.state==='READY')forgetCheckpoint(storage,attempt.record.client_message_id);
    }
  },[attempts]);
  useEffect(()=>{
    let active=true;
    let generation=0;
    let retry:number|undefined;
    const load=async()=>{
      window.clearTimeout(retry);
      const current=++generation;
      try{
        const response=await fetch('/api/product-capabilities',{
          method:'GET',credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(8_000)
        });
        if(!response.ok)throw new HistoryFailure(response.status,response.status>=500?'unavailable':'invalid');
        const decoded=decodeRuntimeCapability(await response.json().catch(error=>{
          if(error instanceof SyntaxError)return null;
          throw error;
        }));
        if(!decoded)throw new HistoryFailure(0,'invalid');
        if(!active||current!==generation)return;
        setConnectionFailure('capability',false);
        setRuntimeCapability(decoded);setCapabilityState('ready');
      }catch(error){
        if(!active||current!==generation)return;
        const connectionFailed=!(error instanceof HistoryFailure)||isChatConnectionFailure(error);
        setConnectionFailure('capability',connectionFailed);
        if(connectionFailed){
          setCapabilityState(previous=>previous==='ready'?previous:'unavailable');
          retry=window.setTimeout(refresh,5000);
        }else{
          setRuntimeCapability(blockedCapability());setCapabilityState('unavailable');
        }
      }
    };
    const refresh=()=>{if(document.visibilityState==='visible')void load();};
    const offline=()=>setConnectionFailure('browser',true);
    const online=()=>{setConnectionFailure('browser',false);refresh();};
    if(navigator.onLine===false)offline();
    void load();
    window.addEventListener('focus',refresh);
    window.addEventListener('offline',offline);
    window.addEventListener('online',online);
    document.addEventListener('visibilitychange',refresh);
    return ()=>{
      active=false;generation++;
      window.clearTimeout(retry);
      window.removeEventListener('focus',refresh);
      window.removeEventListener('offline',offline);
      window.removeEventListener('online',online);
      document.removeEventListener('visibilitychange',refresh);
    };
  },[setConnectionFailure]);
  const invalidate=useCallback((e:unknown,confirmed=true):boolean=>{
    if(!(e instanceof HistoryFailure&&e.reason==='unauthorized'))return false;
    lost.current=true;
    setSessionInvalidated(true);
    setCoachAccess(null);
    ownerFence.current.invalidate();
    scrollPositions.current.clear();
    rememberedScroll.current=null;
    try{window.sessionStorage.removeItem('coach-chat-scroll');}catch{/* Storage is optional. */}
    const s=sessionStore();if(s){forgetCheckpoints(s);forgetCoachCheckpoints(s);}
    for(const controller of controllers.current.values())controller.abort();
    controllers.current.clear();
    cancelled.current.clear();
    setLocallyStoppedMessages(new Set());
    setStopNotice(false);
    attemptsRef.current={};
    threadEpochs.current={};
    listEpoch.current++;
    privacyEpoch.current++;
    setAttempts({});setList({items:[],next:null,more:false});
    archiveEpoch.current++;
    setArchive({items:[],next:null,more:false});
    setFolderList([]);setFolderPages({});setOpenFolders({});
    folderDialog.current?.close();moveDialog.current?.close();
    setFolderMenu(null);setAccountMenu(null);
    settingsDialog.current?.close();
    supportDialog.current?.close();
    planDialog.current?.close();profileDialog.current?.close();personalDialog.current?.close();
    logoutDialog.current?.close();
    setConversationMenu(null);cancelLongPress();
    setConversationSidebar({});setThreads({});setSelected('draft:new');setDrafts({});
    coachRetry.current.clear();coachRecovery.current.abort();
    for(const pending of coachPending.current.values())pending.controller.abort();
    coachPending.current.clear();setCoachPendingViews({});setCoachNotices({});
    setCoachFailures({});setCoachTurns({});setRestoredCoachPending({});
    setListState(recoverExpiredSession&&!confirmed?'error':'unauthorized');
    setQuota(null);setBillingTitle('');setPlanOpen(false);setSupportOpen(false);setError('');setListWarning(false);setThreadWarning(null);
    setConnectionFailures(new Set());
    if(recoverExpiredSession&&confirmed)window.location.replace('/login?reason=session_expired');
    return true;
  },[recoverExpiredSession,cancelLongPress]);
  const refreshQuota=useCallback(async()=>{
    if(!liveMode||lost.current)return;
    const epoch=privacyEpoch.current;
    try{
      const value=await dailyQuota();
      if(!lost.current&&privacyEpoch.current===epoch)setQuota(value);
    }catch(e){if(!invalidate(e)&&privacyEpoch.current===epoch)setQuota(null);}
  },[invalidate,liveMode]);
  useEffect(()=>{
    if(listState!=='ready'||!liveMode)return;
    const refresh=()=>{if(document.visibilityState==='visible')void refreshQuota();};
    refresh();
    const timer=window.setInterval(refresh,60000);
    window.addEventListener('focus',refresh);
    return ()=>{window.clearInterval(timer);window.removeEventListener('focus',refresh);};
  },[listState,liveMode,refreshQuota]);
  const matchOwner=useCallback((owner:string):boolean=>{
    if(ownerFence.current.observe(owner))return true;
    invalidate(new HistoryFailure(401,'unauthorized'),false);
    return false;
  },[invalidate]);
  const loadList=useCallback(async (append=false,cursor:string|null=null)=>{
    if(lost.current)return;
    const epoch=++listEpoch.current;
    try{
      const page=await retryHistoryRead(()=>conversations(20,append?cursor:null,logoutCsrf?'active':null,logoutCsrf?'-':null),
        ()=>!lost.current&&listEpoch.current===epoch);
      if(lost.current||listEpoch.current!==epoch||!matchOwner(page.owner))return;
      const visible=page.items.filter(item=>!deletedThreads.current.has(item.id));
      if(append)paged.current=true;
      setList(prev=>({
        items:append?mergeUnique(prev.items,visible,x=>x.id):
          paged.current?mergeUnique(visible,prev.items,x=>x.id):visible,
        next:!append&&paged.current?prev.next:page.next,
        more:!append&&paged.current?prev.more:page.more,
      }));
      setListState('ready');
      setListWarning(false);
      setConnectionFailure('list',false);
      if(!append&&initialSelection.current){
        initialSelection.current=false;
        const remembered=new URL(window.location.href).searchParams.get('chat');
        const restored=remembered&&/^[A-Za-z0-9_-]{1,64}$/.test(remembered)?remembered:visible[0]?.id;
        if(restored)setSelected(current=>current==='draft:new'?restored:current);
      }
      return true;
    }catch(e){
      if(lost.current||listEpoch.current!==epoch||invalidate(e))return;
      // An invalid owner-bearing page cannot safely coexist with a prior
      // owner's visible messages, composer and checkpoint correlations.
      if(e instanceof HistoryFailure&&e.reason==='invalid'){
        invalidate(new HistoryFailure(401,'unauthorized'),false);return;
      }
      const connectionFailed=isChatConnectionFailure(e);
      setConnectionFailure('list',connectionFailed);
      setListWarning(!connectionFailed);
      if(!connectionFailed)for(const id of Object.keys(threadEpochs.current))threadEpochs.current[id]++;
      setListState(current=>current==='ready'?current:'error');
    }
  },[invalidate,matchOwner,logoutCsrf,setConnectionFailure]);
  const refreshFolders=useCallback(async()=>{
    if(!logoutCsrf||lost.current)return;
    const epoch=privacyEpoch.current;
    const request=++folderListRead.current;
    try{
      const data=await folders();
      if(!lost.current&&privacyEpoch.current===epoch&&folderListRead.current===request&&matchOwner(data.owner))setFolderList(data.items);
    }catch(error){invalidate(error);}
  },[invalidate,logoutCsrf,matchOwner]);
  useEffect(()=>{
    const timer=window.setTimeout(()=>void refreshFolders(),0);
    return ()=>window.clearTimeout(timer);
  },[refreshFolders]);

  const loadFolder=useCallback(async (id:string,cursor:string|null=null)=>{
    if(lost.current)return;
    const epoch=privacyEpoch.current;
    const request=(folderReads.current.get(id)??0)+1;
    folderReads.current.set(id,request);
    try{
      const page=await conversations(20,cursor,'active',id);
      if(lost.current||epoch!==privacyEpoch.current||folderReads.current.get(id)!==request||!matchOwner(page.owner))return;
      setFolderPages(previous=>({...previous,[id]:{items:cursor?
        mergeUnique(previous[id]?.items??[],page.items,item=>item.id):page.items,next:page.next,more:page.more}}));
    }catch(error){
      if(!lost.current&&epoch===privacyEpoch.current&&!invalidate(error))
        setError('بازخوانی پوشه انجام نشد.');
    }
  },[invalidate,matchOwner]);

  function refreshFolderViews(){
    void refreshFolders();
    for(const id of Object.keys(openFolders))if(openFolders[id])void loadFolder(id);
  }

  async function saveFolder(){
    if(!logoutCsrf||lost.current||sidebarMutation.current)return;
    sidebarMutation.current=true;setSidebarBusy(true);setFolderError('');
    const {action,id}=folderEdit;
    const name=folderEdit.name.trim();
    try{
      await updateFolder(action==='create'?{action,name}:action==='rename'?{action,id,name}:{action,id},logoutCsrf);
      if(lost.current)return;
      folderDialog.current?.close();
      if(action==='delete'){
        folderReads.current.set(id,(folderReads.current.get(id)??0)+1);
        setFolderList(items=>items.filter(item=>item.id!==id));
        setOpenFolders(old=>{const next={...old};delete next[id];return next;});
        setFolderPages(old=>{const next={...old};delete next[id];return next;});
        for(const [thread,sidebar] of Object.entries(conversationSidebar))
          if(sidebar.folderId===id)threadEpochs.current[thread]=(threadEpochs.current[thread]??0)+1;
        setConversationSidebar(old=>Object.fromEntries(Object.entries(old).map(([thread,sidebar])=>
          [thread,sidebar.folderId===id?{...sidebar,folderId:null}:sidebar])));
        paged.current=false;await loadList();
        if(!selectedRef.current.startsWith('draft:'))void loadThread(selectedRef.current);
      }
      await refreshFolders();
    }catch(error){
      if(!invalidate(error))setFolderError(error instanceof HistoryFailure&&error.status===409?
        'پوشه‌ای با این نام وجود دارد.':'تغییر پوشه انجام نشد. دوباره تلاش کنید.');
    }finally{sidebarMutation.current=false;setSidebarBusy(false);}
  }
  const loadThread=useCallback(async (id:string,append=false,cursor:string|null=null,pendingMessage:string|null=null)=>{
    if(lost.current||id.startsWith('draft:'))return;
    const epoch=(threadEpochs.current[id]??0)+1;
    const privacyAtStart=privacyEpoch.current;
    threadEpochs.current[id]=epoch;
    try{
      const page=await retryHistoryRead(()=>messages(id,30,append?cursor:null),
        ()=>!lost.current&&privacyEpoch.current===privacyAtStart&&threadEpochs.current[id]===epoch);
      if(lost.current||privacyEpoch.current!==privacyAtStart||
         threadEpochs.current[id]!==epoch||!matchOwner(page.owner))return;
      const coachAnswers=logoutCsrf?await readCoachHistory(id,page.owner,page.items.filter(item=>item.role==='user').map(item=>item.id)):{};
      if(lost.current||privacyEpoch.current!==privacyAtStart||threadEpochs.current[id]!==epoch)return;
      setConnectionFailure(`thread:${id}`,false);
      setThreadWarning(current=>current===id?null:current);
      if(page.sidebar){
        const sidebar=page.sidebar;
        setConversationSidebar(old=>({...old,[id]:sidebar}));
      }
      setThreads(all=>{
        if(privacyEpoch.current!==privacyAtStart)return all;
        const prev=all[id];
        return {...all,[id]:{
          items:append&&prev?mergeUnique(prev.items,page.items,x=>x.id):page.items,
          answers:append&&prev?mergeUnique(prev.answers,page.answers,x=>x.id):page.answers,
          liveAnswers:append&&prev?{...prev.liveAnswers,...page.liveAnswers}:page.liveAnswers,
          coachAnswers:append&&prev?{...prev.coachAnswers,...coachAnswers}:coachAnswers,
          next:page.next,more:page.more
        }};
      });
      function reconcile(page:Awaited<ReturnType<typeof messages>>){
        const receivedAt=Date.now();
        setAttempts(all=>{
          if(privacyEpoch.current!==privacyAtStart||lost.current||deletedThreads.current.has(id))return all;
          let next=all;
          for(const [key,attempt] of Object.entries(all)){
            if(attempt.viewId!==id||!attempt.messageId||(attempt.live&&attempt.live.state!=='PENDING'&&attempt.live.failure==='TIMEOUT')||
               attempt.live?.state==='READY'||attempt.phase==='cancelled'||cancelled.current.has(key))continue;
            const result=page.liveAnswers[attempt.messageId];
            if(result?.state!=='READY'&&(result?.state!=='REVIEW_REQUIRED'||attempt.retry))continue;
            const question=page.items.find(message=>message.id===attempt.messageId)?.text;
            next={...next,[key]:{...attempt,live:result,question:attempt.question??question??null,
              responseMs:result.state==='READY'?Math.max(0,receivedAt-attempt.record.created_at):undefined}};
          }
          return next;
        });
      }
      reconcile(page);
      // History is oldest-first. A pending turn may be beyond the visible page.
      // Inspect subsequent pages without changing the user's pagination.
      let candidate=page;
      const seen=new Set<string>();
      while(pendingMessage&&!candidate.items.some(message=>message.id===pendingMessage)&&
            candidate.next&&!seen.has(candidate.next)){
        seen.add(candidate.next);
        try{
          candidate=await messages(id,30,candidate.next);
        }catch(e){
          if(isChatConnectionFailure(e)||e instanceof HistoryFailure&&['invalid','unauthorized'].includes(e.reason))throw e;
          // The visible page loaded. A background search for a pending
          // message can be retried by polling without a pane-level warning.
          return;
        }
        if(lost.current||privacyEpoch.current!==privacyAtStart||
           threadEpochs.current[id]!==epoch||!matchOwner(candidate.owner))return;
        reconcile(candidate);
      }
    }catch(e){
      if(privacyEpoch.current!==privacyAtStart)return;
      if(lost.current||threadEpochs.current[id]!==epoch||invalidate(e))return;
      if(e instanceof HistoryFailure&&e.reason==='invalid'){
        invalidate(new HistoryFailure(401,'unauthorized'),false);return;
      }
      const connectionFailed=isChatConnectionFailure(e);
      setConnectionFailure(`thread:${id}`,connectionFailed);
      if(!connectionFailed)setThreadWarning(id);
    }
  },[invalidate,matchOwner,setConnectionFailure,logoutCsrf]);
  const probe=useCallback(async (record:AttemptCheckpoint)=>{
    if(lost.current||cancelled.current.has(record.client_message_id)||
       polling.current.has(record.client_message_id))return;
    const controller=controllers.current.get(record.client_message_id)??new AbortController();
    controllers.current.set(record.client_message_id,controller);
    const privacyAtStart=privacyEpoch.current;
    polling.current.add(record.client_message_id);
    let historyTarget=attemptsRef.current[record.client_message_id];
    let needsHistory=liveMode;
    try{
      const status=await recoverStatus(statusCorrelators(record),controller.signal);
      if(lost.current||controller.signal.aborted||privacyEpoch.current!==privacyAtStart)return;
      const old=attemptsRef.current[record.client_message_id];
      if(old?.attemptId&&status.attemptId&&old.attemptId!==status.attemptId){
        setAttempts(all=>controller.signal.aborted||privacyEpoch.current!==privacyAtStart?all:{...all,[record.client_message_id]:{
          ...all[record.client_message_id],phase:'status_error',
          sources:null,sourcesUnavailable:true,engine:null,engineUnavailable:true,
          answer:null,live:undefined,attemptId:null,messageId:null}});
        return;
      }
      const resultPhase=status.status==='answer_committed'&&!isVerifiedLiveAnswer(status.answer)
        ?'invalid_answer':status.status;
      const confirmedId=status.id;
      if(liveMode&&historyTarget&&confirmedId&&status.messageId&&!historyTarget.messageId){
        const messageId=status.messageId;
        historyTarget={...historyTarget,viewId:confirmedId,messageId};
        setAttempts(all=>{
          const previous=all[record.client_message_id];
          if(!previous||controller.signal.aborted||privacyEpoch.current!==privacyAtStart)return all;
          return {...all,[record.client_message_id]:{
            ...previous,viewId:confirmedId,messageId,confirmed:true,
          }};
        });
        const priorView=attemptsRef.current[record.client_message_id]?.viewId;
        setSelected(current=>priorView===current&&current.startsWith('draft:')?confirmedId:current);
      }
      const live=liveMode&&status.attemptId&&['attempt_pending','attempt_unknown','failed'].includes(status.status)
        ?await recoverLiveResult(statusCorrelators(record),status.attemptId,status.attemptTraceId,controller.signal)
        :undefined;
      needsHistory=liveMode&&live?.state!=='READY';
      let technical:EngineStatus|null=null;
      let engineUnavailable=false;
      if(!liveMode&&status.status!=='not_found'){
        try{
          technical=await recoverEngineStatus(statusCorrelators(record));
          if(technical&&status.attemptId&&technical.attemptId&&
             (technical.attemptId!==status.attemptId||
              (status.attemptTraceId!==null&&
               technical.attemptTraceId!==status.attemptTraceId)))
            throw new HistoryFailure(0,'invalid');
        }catch(e){
          if(controller.signal.aborted||privacyEpoch.current!==privacyAtStart)return;
          if(invalidate(e)||lost.current)return;
          if(isChatConnectionFailure(e))throw e;
          engineUnavailable=true;
        }
      }
      let sources:RetrievedSources|null=null;
      let sourcesUnavailable=false;
      if(!liveMode&&status.status!=='not_found'&&status.attemptId!==null){
        try{
          sources=await recoverRetrievedSources(statusCorrelators(record));
          if(sources&&(sources.attemptId!==status.attemptId||
             sources.attemptTraceId!==status.attemptTraceId))
            throw new HistoryFailure(0,'invalid');
        }catch(e){
          if(controller.signal.aborted||privacyEpoch.current!==privacyAtStart)return;
          if(invalidate(e)||lost.current)return;
          if(isChatConnectionFailure(e))throw e;
          sourcesUnavailable=true;
        }
      }
      if(lost.current||controller.signal.aborted||privacyEpoch.current!==privacyAtStart)return;
      setConnectionFailure(`status:${record.client_message_id}`,false);
      const receivedAt=Date.now();
      setAttempts(all=>{
        if(controller.signal.aborted||privacyEpoch.current!==privacyAtStart)return all;
        const previous=all[record.client_message_id];
        if(!previous||isTerminal(previous.phase)||
           (previous.live&&previous.live.state!=='PENDING'))return all;
        return {...all,[record.client_message_id]:{
          ...previous,phase:resultPhase,sendFailure:status.status==='not_found'?previous.sendFailure:undefined,attemptId:status.attemptId??previous.attemptId,
          messageId:status.messageId??previous.messageId,answer:status.answer,live,
          responseMs:live?.state==='READY'?Math.max(0,receivedAt-previous.record.created_at):undefined,
          engine:technical,engineUnavailable,
          sources,sourcesUnavailable,
          record:status.id?{...previous.record,resolved_conversation_id:status.id}:previous.record,
          viewId:status.id??previous.viewId,
          confirmed:previous.confirmed||status.status!=='not_found'
        }};
      });
      if(historyTarget&&confirmedId&&status.messageId)
        historyTarget={...historyTarget,viewId:confirmedId,messageId:status.messageId};
      if(controller.signal.aborted||privacyEpoch.current!==privacyAtStart)return;
      if(confirmedId&&status.status!=='not_found'){
        const s=sessionStore();
        if(s){
          if(live?.state==='READY')forgetCheckpoint(s,record.client_message_id);
          else if(attemptsRef.current[record.client_message_id]?.live?.state!=='READY')
            retainCheckpoint(s,{...record,resolved_conversation_id:confirmedId});
        }
        setSelected(current=>old?.viewId===current&&current.startsWith('draft:')?confirmedId:current);
        if(!old?.confirmed||old.messageId!==status.messageId)void loadList();
        if(!old?.confirmed||old.messageId!==status.messageId||live?.state==='READY'||
            (!liveMode&&old.phase!==resultPhase))void loadThread(confirmedId);
      }
    }catch(e){
      if(controller.signal.aborted||privacyEpoch.current!==privacyAtStart)return;
      if(!invalidate(e)&&!lost.current){
        const connectionFailed=isChatConnectionFailure(e);
        setConnectionFailure(`status:${record.client_message_id}`,connectionFailed);
        if(connectionFailed)return;
        setAttempts(all=>{
          const prev=all[record.client_message_id];
          if(!prev||isTerminal(prev.phase)||(prev.live&&prev.live.state!=='PENDING'))return all;
          return {...all,[record.client_message_id]:liveMode
            ?{...prev,phase:'status_error'}
            :{...prev,phase:'status_error',answer:null,live:undefined,engine:null,engineUnavailable:true,
               sources:null,sourcesUnavailable:true,attemptId:null,messageId:null}};
        });
      }
    }finally{
      try{
        if(needsHistory&&historyTarget?.messageId&&
           attemptsRef.current[record.client_message_id]?.live?.state!=='READY'&&
           !lost.current&&!controller.signal.aborted&&
           privacyEpoch.current===privacyAtStart&&!deletedThreads.current.has(historyTarget.viewId))
          await loadThread(historyTarget.viewId,false,null,historyTarget.messageId);
      }finally{polling.current.delete(record.client_message_id);}
    }
  },[invalidate,loadList,loadThread,liveMode,setConnectionFailure]);
  useEffect(()=>{
    let active=true;
    queueMicrotask(()=>{
      if(!active)return;
      const s=sessionStore();
      const saved=s?readCheckpoints(s):[];
      setAttempts(all=>{
        const next={...all};
        for(const record of saved)if(!next[record.client_message_id])
          next[record.client_message_id]={
            record,viewId:record.resolved_conversation_id??
              record.requested_conversation_id??'draft:new',
            question:null,phase:'transport_unknown',
            attemptId:null,messageId:null,answer:null,confirmed:false,
            engine:null,engineUnavailable:false,
            sources:null,sourcesUnavailable:false};
        return next;
      });
      restoreQueue.current=saved;
      if(s){
        const restored=readCoachCheckpoints(s);
        const pending:Record<string,string[]>={};
        for(const row of restored)(pending[row.viewId]??=[]).push(row.key);
        setRestoredCoachPending(pending);
        const draft=!new URL(window.location.href).searchParams.has('chat')&&restored.filter(row=>row.viewId.startsWith('draft:')).at(-1);
        if(draft){initialSelection.current=false;setSelected(id=>id==='draft:new'?draft.viewId:id);}
      }
      void loadList();
    });
    return ()=>{active=false;};
  },[loadList]);
  useEffect(()=>{
    // A saved correlation has no authorization power and contains no owner.
    // Do not issue any recovery GET until the signed BFF conversation page
    // establishes a valid, consistent current owner.
    if(listState!=='ready'||lost.current)return;
    const saved=restoreQueue.current;
    restoreQueue.current=[];
    for(const record of saved)void probe(record);
  },[listState,probe]);
  useEffect(()=>{
    if(listState!=='ready'||!selected||selected.startsWith('draft:'))return;
    let active=true;
    // Load thread only after a signed owner-scoped list revalidates. A
    // recovered GET must fetch the same conversation again, not reveal a
    // cached thread from before the temporary identity outage.
    queueMicrotask(()=>{
      if(active)void loadThread(selected);
    });
    return ()=>{active=false;};
  },[selected,loadThread,listState]);
  const refreshHistory=useCallback(async (forceThread=false)=>{
    if(await loadList()){
      setError('');setErrorCode(undefined);
      setConnectionFailure('coach',false);
      if(forceThread||threadWarning===selected||connectionFailures.has(`thread:${selected}`))await loadThread(selected);
    }
  },[loadList,loadThread,selected,threadWarning,connectionFailures,setConnectionFailure]);
  useEffect(()=>{
    // A read-only identity heartbeat detects a revoked session or account
    // rotation even when no Attempt is pending. It never dispatches C018.
    const refresh=()=>{if(!lost.current&&document.visibilityState==='visible')
      void refreshHistory();};
    const reconnect=()=>{if(!lost.current)void refreshHistory(true);};
    const timer=window.setInterval(refresh,15000);
    window.addEventListener('focus',refresh);
    window.addEventListener('online',reconnect);
    document.addEventListener('visibilitychange',refresh);
    return ()=>{
      window.clearInterval(timer);
      window.removeEventListener('focus',refresh);
      window.removeEventListener('online',reconnect);
      document.removeEventListener('visibilitychange',refresh);
    };
  },[refreshHistory]);
  useEffect(()=>{
    const poll=()=>{
      if(lost.current)return;
      for(const attempt of Object.values(attemptsRef.current)){
        if(isTerminal(attempt.phase)||(liveMode&&attempt.live&&attempt.live.state!=='PENDING'))continue;
        if(listState==='ready'&&document.visibilityState!=='hidden')void probe(attempt.record);
      }
    };
    poll();
    const timer=window.setInterval(poll,liveMode?2000:4500);
    if(liveMode){
      window.addEventListener('focus',poll);
      window.addEventListener('online',poll);
      document.addEventListener('visibilitychange',poll);
    }
    return ()=>{
      window.clearInterval(timer);
      window.removeEventListener('focus',poll);
      window.removeEventListener('online',poll);
      document.removeEventListener('visibilitychange',poll);
    };
  },[probe,listState,liveMode]);
  useEffect(()=>{
    if(!liveMode)return;
    const pending=Object.values(attempts).filter(attempt=>
      !isTerminal(attempt.phase)&&(!attempt.live||attempt.live.state==='PENDING')&&!attempt.observationExpired);
    if(!pending.length)return;
    const deadline=Math.min(...pending.map(attempt=>attempt.record.created_at))+150_000;
    const timer=window.setTimeout(()=>{
      const now=Date.now();
      setAttempts(all=>{
        let next=all;
        for(const [id,current] of Object.entries(all)){
          if(isTerminal(current.phase)||(current.live&&current.live.state!=='PENDING')||
             current.observationExpired||now-current.record.created_at<150_000)continue;
          next={...next,[id]:{...current,observationExpired:true}};
        }
        return next;
      });
    },Math.max(1,deadline-Date.now()));
    return ()=>window.clearTimeout(timer);
  },[attempts,liveMode]);
  function newConversation(){
    if(lost.current||listState!=='ready'||!canSend)return;
    openCoachTab('chat',()=>{
      const id='draft:'+crypto.randomUUID();
      setSelected(id);setDrafts(all=>({...all,[id]:''}));
    });
  }
  async function newConversationInFolder(id:string){
    if(!logoutCsrf||lost.current||listState!=='ready'||!canSend||folderCreate.current)return;
    folderCreate.current=true;
    setSidebarBusy(true);
    setError('');
    try{
      const conversation=await createConversation(newCreate(null),{id,csrf:logoutCsrf});
      if(lost.current)return;
      setConversationSidebar(old=>({...old,[conversation]:{title:null,folderId:id,pinnedAt:null}}));
      setSelected(conversation);
      openCoachTab('chat');
      restoreComposer.current=true;
      setOpenFolders(old=>({...old,[id]:true}));
      void loadFolder(id);
      void refreshFolders();
    }catch(error){
      if(!invalidate(error))setError('ایجاد گفت‌وگو در پوشه کامل نشد.');
    }finally{
      folderCreate.current=false;
      setSidebarBusy(false);
      if(!lost.current)void loadList();
    }
  }
  async function loadArchive(cursor:string|null=null){
    if(!logoutCsrf||lost.current)return;
    const epoch=++archiveEpoch.current;
    setArchiveState('loading');
    try{
      const page=await retryHistoryRead(()=>conversations(20,cursor,'archived'),
        ()=>!lost.current&&epoch===archiveEpoch.current);
      if(lost.current||epoch!==archiveEpoch.current||!matchOwner(page.owner))return;
      const items=page.items.filter(item=>!deletedThreads.current.has(item.id));
      setArchive(old=>({items:cursor?mergeUnique(old.items,items,item=>item.id):items,
        next:page.next,more:page.more}));
      setArchiveState('ready');
    }catch(error){
      if(lost.current||epoch!==archiveEpoch.current||invalidate(error))return;
      if(error instanceof HistoryFailure&&error.reason==='invalid'){
        invalidate(new HistoryFailure(401,'unauthorized'),false);return;
      }
      setArchiveState('error');
    }
  }
  function accountAction(open:()=>void){
    accountTrigger.current?.focus({preventScroll:true});
    setAccountMenu(null);
    open();
  }
  function chooseSettings(tab:SettingsTab){
    setSettingsTab(tab);
    if(tab==='archive')void loadArchive();
    if(tab==='usage')void refreshQuota();
  }
  function openSettings(tab:SettingsTab){
    accountAction(()=>{
      chooseSettings(tab);
      settingsDialog.current?.showModal();
    });
  }
  async function changeSidebar(target:ConversationView,mutation:SidebarMutation){
    if(!logoutCsrf||lost.current||sidebarMutation.current)return;
    sidebarMutation.current=true;
    setSidebarBusy(true);
    setError('');
    try{
      await updateConversationSidebar(target.id,mutation,logoutCsrf);
      if(lost.current)return;
      if(mutation.action==='rename'){
        setConversationSidebar(old=>old[target.id]?{...old,[target.id]:{...old[target.id],title:mutation.value}}:old);
        setList(old=>({...old,items:old.items.map(item=>
          item.id===target.id?{...item,title:mutation.value}:item)}));
        setFolderPages(old=>Object.fromEntries(Object.entries(old).map(([id,page])=>[id,{
          ...page,items:page.items.map(item=>item.id===target.id?{...item,title:mutation.value}:item),
        }])));
        renameDialog.current?.close();
        return;
      }else if(mutation.action==='archive'){
        setList(old=>({...old,items:old.items.filter(item=>item.id!==target.id)}));
        setArchive(old=>({...old,items:old.items.filter(item=>item.id!==target.id)}));
        if(settingsDialog.current?.open)void loadArchive();
      }
      if(mutation.action==='move'){
        moveDialog.current?.close();
        const folder=mutation.value;
        threadEpochs.current[target.id]=(threadEpochs.current[target.id]??0)+1;
        setConversationSidebar(old=>({...old,[target.id]:{
          title:target.title,folderId:folder,pinnedAt:target.pinnedAt??null,
        }}));
        if(folder&&target.id===selected&&!openFolders[folder]){
          setOpenFolders(old=>({...old,[folder]:true}));
          void loadFolder(folder);
        }
      }
      paged.current=false;
      await loadList();
      refreshFolderViews();
    }catch(e){
      if(!invalidate(e))setError('تغییر گفت‌وگو انجام نشد. دوباره تلاش کنید.');
    }finally{
      sidebarMutation.current=false;
      setSidebarBusy(false);
    }
  }
  async function confirmDelete(){
    if(!deleteTarget||!logoutCsrf||deleting)return;
    const id=deleteTarget.id;
    setDeleting(true);
    try{
      await softDeleteConversation(id,logoutCsrf);
    }catch(e){
      if(invalidate(e))return;
      setError('حذف گفت‌وگو انجام نشد. دوباره تلاش کنید.');
      if(e instanceof HistoryFailure&&e.status===404)void loadList();
      return;
    }finally{setDeleting(false);}
    if(lost.current)return;
    deletedThreads.current.add(id);
    setFolderPages(old=>Object.fromEntries(Object.entries(old).map(([folder,page])=>
      [folder,{...page,items:page.items.filter(item=>item.id!==id)}])));
    threadEpochs.current[id]=(threadEpochs.current[id]??0)+1;
    setList(old=>({...old,items:old.items.filter(item=>item.id!==id)}));
    setArchive(old=>({...old,items:old.items.filter(item=>item.id!==id)}));
    setThreads(old=>{const next={...old};delete next[id];return next;});
    if(selected===id){
      restoreComposer.current=true;
      setSelected('draft:'+crypto.randomUUID());
    }
    deleteDialog.current?.close();
    settingsDialog.current?.close();
    if(selected!==id)composerInput.current?.focus({preventScroll:true});
    void loadList();
    refreshFolderViews();
  }
  function stopAttempt(attempt:Attempt){
    const id=attempt.record.client_message_id;
    cancelled.current.add(id);
    controllers.current.get(id)?.abort();
    controllers.current.delete(id);
    if(attempt.messageId){
      const messageId=attempt.messageId;
      setLocallyStoppedMessages(old=>new Set([...old,messageId]));
    }
    const store=sessionStore();
    if(store)forgetCheckpoint(store,id);
    const next={...attemptsRef.current};
    delete next[id];
    attemptsRef.current=next;
    setAttempts(old=>{const updated={...old};delete updated[id];return updated;});
    setStopNotice(true);
    setError('');
    restoreComposer.current=true;
    composerInput.current?.focus({preventScroll:true});
    if(liveMode&&logoutCsrf){
      const epoch=privacyEpoch.current;
      const signal=async()=>{
        for(const delay of [0,400,1200]){
          if(delay)await new Promise(resolve=>window.setTimeout(resolve,delay));
          if(lost.current||privacyEpoch.current!==epoch)return;
          const message=await cancelMessage(statusCorrelators(attempt.record),logoutCsrf);
          if(message){
            setLocallyStoppedMessages(old=>new Set([...old,message]));
            if(!attempt.viewId.startsWith('draft:'))void loadThread(attempt.viewId);
            return;
          }
        }
      };
      const pending=signal().catch(()=>undefined).finally(()=>{
        if(stopping.current.get(attempt.viewId)===pending)stopping.current.delete(attempt.viewId);
      });
      stopping.current.set(attempt.viewId,pending);
    }
  }
  function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    const question=(drafts[selected]??'').trim();
    const savedRetry=coachFailures[selected]?.retry;
    if(savedRetry?.question===question&&savedRetry.clarificationMessage&&canUseCoach){
      void submitCoach(question,savedRetry.tool,savedRetry.lesson,savedRetry.clarificationMessage);
      return;
    }
    const latestReply=localTurns.filter(turn=>!renderedIds.has(turn.id)).at(-1)?.result??
      (lastUser?messagesFor?.coachAnswers[lastUser.id]:undefined);
    const awaitingClarification=latestReply?.widgets.some(widget=>widget.kind==='clarification');
    if(lesson||(liveMode||awaitingClarification)&&canUseCoach&&new TextEncoder().encode(question).byteLength<=3500){
      void submitCoach(question,awaitingClarification?undefined:lesson?'lesson':undefined);
      return;
    }
    void submitQuestion(question);
  }
  async function submitCoach(question:string,tool?:CoachTool,retryLesson?:string[],clarificationMessage?:string){
    if(!logoutCsrf||!canUseCoach||!question||coachPending.current.has(selected)||lost.current||
       Object.values(attemptsRef.current).some(a=>a.viewId===selected&&!isTerminal(a.phase)&&(!a.live||a.live.state==='PENDING')))return;
    if(navigator.onLine===false){setConnectionFailure('browser',true);return;}
    const threadId=selected;
    const selectedLesson=tool==='lesson'?(retryLesson??lesson):undefined;
    const identity=JSON.stringify([threadId,question,tool,selectedLesson,clarificationMessage]);
    const key=restoredCoachPending[threadId]?.[0]??coachRetry.current.get(identity)??crypto.randomUUID();
    const store=sessionStore();
    if(!store||!retainCoachCheckpoint(store,{key,viewId:threadId,after:clarificationMessage??lastUser?.id??null,created_at:Date.now()})){
      setCoachFailures(current=>({...current,[threadId]:{code:'TEMPORARY_UNAVAILABLE',
        label:'امکان ذخیرهٔ شناسهٔ پیگیری وجود ندارد؛ پرسش ارسال نشد.'}}));return;
    }
    coachRetry.current.set(identity,key);
    const pending:PendingCoach={key,viewId:threadId,question,after:clarificationMessage??lastUser?.id??null,
      started:Date.now(),controller:new AbortController(),stopping:false};
    coachPending.current.set(threadId,pending);
    setCoachPendingViews(current=>({...current,[threadId]:pending}));
    setError('');setErrorCode(undefined);setCoachNotices(current=>({...current,[threadId]:''}));
    setCoachFailures(current=>({...current,[threadId]:undefined}));
    jumpOnSend.current=true;
    if(!tool)setDrafts(current=>({...current,[threadId]:''}));
    try{
      const result=await requestCoachTurn({question,idempotency_key:key,tool,lesson:selectedLesson,conversation_id:threadId.startsWith('draft:')?null:threadId,clarification_message_id:clarificationMessage},logoutCsrf,pending.controller.signal);
      if(lost.current||pending.controller.signal.aborted)return;
      setConnectionFailure('coach',false);
      coachRetry.current.delete(identity);
      forgetCoachCheckpoint(store,key);
      clearRestoredCoachPending(threadId,key);
      if(result===null){finishCoachPending(pending);void submitQuestion(question);return;}
      presentCoachTurn(threadId,key,pending.after,question,result);
      setDrafts(current=>({...current,[threadId]:''}));setLesson(undefined);
      if(result.needs_snapshot)openOnboarding();
      if(result.widgets.some(widget=>widget.kind==='snapshot_delta'))window.dispatchEvent(new Event('coach-context-updated'));
    }catch(cause){
      if(lost.current||pending.controller.signal.aborted||invalidate(cause))return;
      if(!tool)setDrafts(current=>({...current,[threadId]:current[threadId]||question}));
      if(cause instanceof HistoryFailure&&cause.reason==='offline'){
        setConnectionFailure('coach',true);
      }else{
        if(cause instanceof HistoryFailure&&cause.reason==='quota'&&cause.dailyQuota){setQuota(cause.dailyQuota);forgetCoachCheckpoint(store,key);clearRestoredCoachPending(threadId,key);}
        setCoachFailures(current=>({...current,[threadId]:{code:historyErrorCode(cause),label:failureLabel(cause),
          retry:{question,tool,lesson:selectedLesson,clarificationMessage},key:cause instanceof HistoryFailure&&['quota','unauthorized'].includes(cause.reason)?undefined:key}}));
      }
    }finally{if(!pending.stopping)finishCoachPending(pending);}
  }
  function stopSavedCoach(key:string){
    const store=sessionStore();
    const checkpoint=store?readCoachCheckpoints(store).find(row=>row.key===key&&row.viewId===selected):undefined;
    if(!checkpoint||coachPending.current.has(selected))return;
    const pending:PendingCoach={key,viewId:selected,question:coachFailures[selected]?.retry?.question??'',after:checkpoint.after,
      started:checkpoint.created_at,controller:new AbortController(),stopping:false};
    coachPending.current.set(selected,pending);
    setCoachPendingViews(current=>({...current,[selected]:pending}));
    void stopCoach(pending);
  }
  async function stopCoach(pending:PendingCoach){
    if(!logoutCsrf||pending.stopping||lost.current)return;
    pending.stopping=true;
    pending.controller.abort();
    setCoachPendingViews(current=>({...current,[pending.viewId]:{...pending}}));
    const store=sessionStore();
    try{
      const receipt=await cancelCoachTurn(pending.key,logoutCsrf);
      if(lost.current)return;
      if(receipt.state==='UNKNOWN')throw new HistoryFailure(0,'unknown');
      if(store)forgetCoachCheckpoint(store,pending.key);
      clearRestoredCoachPending(pending.viewId,pending.key);
      setCoachFailures(current=>({...current,[pending.viewId]:undefined}));
      for(const [identity,key] of coachRetry.current)if(key===pending.key)coachRetry.current.delete(identity);
      if(receipt.state==='READY'&&receipt.result)presentCoachTurn(pending.viewId,pending.key,pending.after,receipt.question,receipt.result);
      setCoachNotices(current=>({...current,[pending.viewId]:receipt.state==='CANCELLED'?'ارسال توسط شما متوقف شد.':
        receipt.result===null?'درخواست پیش از توقف بررسی شده بود؛ ارسال به موتور انجام نشد.':'درخواست پیش از توقف ثبت شده بود؛ نتیجهٔ ثبت‌شده حفظ شد.'}));
      if(receipt.state==='CANCELLED'||receipt.result===null)setDrafts(current=>({...current,[pending.viewId]:current[pending.viewId]||
        (receipt.state==='READY'?receipt.question:pending.question)}));
    }catch(error){
      if(lost.current||invalidate(error))return;
      setRestoredCoachPending(current=>({...current,[pending.viewId]:[...new Set([...(current[pending.viewId]??[]),pending.key])]}));
      setCoachNotices(current=>({...current,[pending.viewId]:'نتیجهٔ توقف هنوز مشخص نیست؛ وضعیت همین درخواست پیگیری می‌شود.'}));
    }finally{finishCoachPending(pending);}
  }
  async function submitQuestion(question:string,retryMessage?:string){
    if(lost.current||listState!=='ready'||!canSend||coachPending.current.has(selected))return;
    if(!question)return;
    if(navigator.onLine===false){
      setConnectionFailure('browser',true);
      return;
    }
    // A draft is a UI-only ID. The API allocates a real conversation on T1.
    const original=selected.startsWith('draft:')?null:selected;
    if(Object.values(attemptsRef.current).some(a=>
        a.viewId===selected&&!isTerminal(a.phase)&&(liveMode?(!a.live||a.live.state==='PENDING'):
          original!==null&&(a.record.resolved_conversation_id??a.record.requested_conversation_id)===original)))
      return;
    setCoachFailures(current=>({...current,[selected]:undefined}));
    const request=newSend(question,original);
    const record=newAttemptCheckpoint(request);
    const s=sessionStore();
    if(!s||!retainCheckpoint(s,record)){
      setError('این مرورگر امکان ذخیرهٔ شناسهٔ پیگیری را ندارد؛ پرسش ارسال نشد.');
      return;
    }
    const controller=new AbortController();
    controllers.current.set(record.client_message_id,controller);
    setStopNotice(false);
    jumpOnSend.current=true;
    restoreComposer.current=true;
    setError('');setErrorCode(undefined);
    if(!retryMessage)setDrafts(all=>({...all,[selected]:''}));
    const attempt:Attempt={record,viewId:selected,question,phase:'sending',attemptId:null,
      retry:!!retryMessage,messageId:retryMessage??null,answer:null,confirmed:false,engine:null,engineUnavailable:false,
      sources:null,sourcesUnavailable:false};
    attemptsRef.current={...attemptsRef.current,[record.client_message_id]:attempt};
    setAttempts(all=>({...all,[record.client_message_id]:attempt}));
    try{
      await stopping.current.get(selected);
      if(controller.signal.aborted||lost.current)return;
      const receipt=await sendMessage(request,controller.signal,retryMessage);
      if(lost.current||controller.signal.aborted)return;
      setError('');setErrorCode(undefined);
      void refreshQuota();
      setAttempts(all=>{const prev=all[record.client_message_id];return prev?
        {...all,[record.client_message_id]:{
          ...prev,
          // A status GET may finish before the delayed POST receipt.
          // The receipt cannot downgrade completed/unknown/failed outcome.
          phase:prev.phase==='sending'?'persisted':prev.phase,sendFailure:undefined,
          record:{...prev.record,resolved_conversation_id:receipt.id},
          viewId:receipt.id,messageId:receipt.messageId,confirmed:true}}:all;});
      retainCheckpoint(s,{...record,resolved_conversation_id:receipt.id});
      if(selected!==receipt.id)setCoachTurns(current=>{
        if(!current[selected])return current;
        const next={...current,[receipt.id]:[...(current[receipt.id]??[]),...current[selected]]};
        delete next[selected];
        return next;
      });
      setSelected(old=>old===selected?receipt.id:old);
      setListWarning(false);
      setThreadWarning(current=>current===receipt.id?null:current);
      void loadList().then(ready=>{if(ready)void loadThread(receipt.id);});
      void probe(record); // GET only
    }catch(e){
      if(controller.signal.aborted||invalidate(e)||lost.current)return;
      if(e instanceof HistoryFailure&&(e.reason==='busy'||e.reason==='quota'||
         (retryMessage&&[404,409,422].includes(e.status)))){
        forgetCheckpoint(s,record.client_message_id);
        setAttempts(all=>{
          const next={...all};
          delete next[record.client_message_id];
          return next;
        });
        if(!retryMessage)setDrafts(all=>({...all,[selected]:all[selected]||question}));
        if(e.reason==='quota'&&e.dailyQuota)setQuota(e.dailyQuota);
        if(e.reason==='quota'&&e.monthlyUsage)setBillingTitle(e.monthlyUsage.plan.title);
        setErrorCode(historyErrorCode(e));setError(failureLabel(e));
        return;
      }
      setAttempts(all=>{const prev=all[record.client_message_id];return prev&&!isTerminal(prev.phase)&&(!prev.live||prev.live.state==='PENDING')?
        {...all,[record.client_message_id]:{...prev,phase:'transport_unknown',
          sendFailure:e instanceof HistoryFailure&&['timeout','unavailable','unusable','invalid'].includes(e.reason)?e:undefined}}:all;});
      if(e instanceof HistoryFailure&&(e.reason==='offline'||e.reason==='unknown'))setConnectionFailure(`status:${record.client_message_id}`,true);
      else if(!liveMode){setErrorCode(historyErrorCode(e));setError(failureLabel(e));}
    }
  }
  // Cached messages and attempt observations are invisible whenever the
  // currently authenticated owner cannot be revalidated.
  const verifiedPage=listState==='ready';
  const canLoadAccess=verifiedPage&&!sessionInvalidated&&Boolean(logoutCsrf);
  const access=canLoadAccess&&coachAccess?.session===logoutCsrf?coachAccess?.access:undefined;
  const canAdmin=access?.admin===true;
  const canReview=access?.specialist===true;
  const organizations=access?.organizations??[];
  useEffect(()=>{
    if(!canLoadAccess||!logoutCsrf)return;
    const session=logoutCsrf;
    const controller=new AbortController();
    let version=0;
    async function refreshAccess(){
      const current=++version;
      try{
        const value=await api('coach-access','GET',undefined,controller.signal) as CoachAccess;
        if(!controller.signal.aborted&&version===current)setCoachAccess({session,access:value});
      }catch{
        if(!controller.signal.aborted&&version===current)setCoachAccess(null);
      }
    }
    void refreshAccess();
    window.addEventListener('focus',refreshAccess);
    return ()=>{
      controller.abort();
      window.removeEventListener('focus',refreshAccess);
    };
  },[canLoadAccess,logoutCsrf]);
  const coachNavTabs=availablePanels({authenticated:canLoadAccess,admin:canAdmin,specialist:canReview,hr:organizations.length>0});
  const currentCoachTab=coachNavTabs.includes(coachTab)?coachTab:'chat';
  const navigationActive:CoachTab=planOpen?'billing':supportOpen?'support':currentCoachTab;

  const onboarding=useRef<HTMLDialogElement>(null);
  const [lesson,setLesson]=useState<string[]>();
  const coachPending=useRef(new Map<string,PendingCoach>());
  const [coachPendingViews,setCoachPendingViews]=useState<Record<string,PendingCoach>>({});
  const activeCoachPending=coachPendingViews[selected];
  const coachBusy=Boolean(activeCoachPending);
  const [coachNotices,setCoachNotices]=useState<Record<string,string>>({});
  function finishCoachPending(pending:PendingCoach){
    if(coachPending.current.get(pending.viewId)!==pending)return;
    coachPending.current.delete(pending.viewId);
    setCoachPendingViews(current=>{const next={...current};delete next[pending.viewId];return next;});
    if(selectedRef.current===pending.viewId)restoreComposer.current=true;
  }
  useEffect(()=>{
    if(restoreComposer.current&&!coachBusy&&!busy&&listState==='ready'&&canSend){
      restoreComposer.current=false;composerInput.current?.focus({preventScroll:true});
    }
  },[coachBusy,busy,listState,canSend,selected]);
  const coachRetry=useRef(new Map<string,string>());
  const coachRecovery=useRef(new AbortController());
  const coachRecoveryPending=useRef(false);
  const [restoredCoachPending,setRestoredCoachPending]=useState<Record<string,string[]>>({});
  function clearRestoredCoachPending(viewId:string,key:string){
    setRestoredCoachPending(current=>({...current,[viewId]:(current[viewId]??[]).filter(value=>value!==key)}));
  }
  const [coachFailures,setCoachFailures]=useState<Record<string,{code:ChatErrorCode;label:string;retry?:{question:string;tool?:CoachTool;lesson?:string[];clarificationMessage?:string};key?:string}|undefined>>({});
  const [coachTurns,setCoachTurns]=useState<Record<string,{id:string;after:string|null;question:string;result:CoachReply}[]>>({});
  const canUseCoach=Boolean(verifiedPage&&canLoadAccess&&logoutCsrf&&listState==='ready'&&!sessionInvalidated);
  const localTurns=canUseCoach?coachTurns[selected]??[]:[];
  useEffect(()=>{
    if(!canUseCoach||lost.current)return;
    const controller=coachRecovery.current;
    let active=true;
    async function recover(){
      const store=sessionStore();
      if(!store||!active||lost.current||coachRecoveryPending.current)return;
      coachRecoveryPending.current=true;
      try{
        for(const checkpoint of readCoachCheckpoints(store)){
          if(!active||lost.current)return;
          if(coachPending.current.has(checkpoint.viewId))continue;
          try{
            const receipt=await recoverCoachTurn(checkpoint.key,controller.signal);
            if(!active||lost.current)return;
            if(coachPending.current.has(checkpoint.viewId)||receipt.state==='UNKNOWN')continue;
            // Another explicit retry may already have completed this receipt.
            if(!readCoachCheckpoints(store).some(row=>row.key===checkpoint.key))continue;
            forgetCoachCheckpoint(store,checkpoint.key);
            clearRestoredCoachPending(checkpoint.viewId,checkpoint.key);
            for(const [identity,key] of coachRetry.current)if(key===checkpoint.key)coachRetry.current.delete(identity);
            setCoachFailures(current=>current[checkpoint.viewId]?.key===checkpoint.key?{...current,[checkpoint.viewId]:undefined}:current);
            if(receipt.state==='CANCELLED'){
              setCoachNotices(current=>({...current,[checkpoint.viewId]:'ارسال توسط شما متوقف شد.'}));continue;
            }
            setCoachNotices(current=>({...current,[checkpoint.viewId]:''}));
            if(receipt.result===null){
              setDrafts(current=>({...current,[checkpoint.viewId]:current[checkpoint.viewId]||receipt.question}));
              continue; // Fallback to History requires an explicit user submission.
            }
            const result=receipt.result;
            presentCoachTurn(checkpoint.viewId,checkpoint.key,checkpoint.after,receipt.question,result);
            setDrafts(current=>({...current,[checkpoint.viewId]:current[checkpoint.viewId]===receipt.question?'':current[checkpoint.viewId]??''}));
            if(result.widgets.some(widget=>widget.kind==='snapshot_delta'))window.dispatchEvent(new Event('coach-context-updated'));
          }catch(error){if(!active||lost.current)return;if(invalidate(error))return;}
        }
      }finally{coachRecoveryPending.current=false;}
    }
    void recover();
    const timer=window.setInterval(recover,4500);
    window.addEventListener('online',recover);
    window.addEventListener('focus',recover);
    document.addEventListener('visibilitychange',recover);
    return ()=>{active=false;window.clearInterval(timer);window.removeEventListener('online',recover);window.removeEventListener('focus',recover);document.removeEventListener('visibilitychange',recover);};
  },[canUseCoach,invalidate]);

  function presentCoachTurn(viewId:string,key:string,after:string|null,question:string,result:CoachReply){
    const target=result.history?.conversation_id??viewId;
    const messageId=result.history?.message_id??key;
    if(deletedThreads.current.has(target)||lost.current)return;
    setCoachTurns(current=>{
      const turns=current[target]??[];
      return turns.some(turn=>turn.id===messageId)?current:{...current,[target]:[...turns,{id:messageId,after,question,result}]};
    });
    if(result.history){
      setSelected(current=>current===viewId?target:current);
      void loadList();
      void loadThread(target);
    }
  }
  const openOnboarding=()=>onboarding.current?.showModal();
  function welcome(result:CoachReply){
    const id=selected;
    presentCoachTurn(id,crypto.randomUUID(),lastUser?.id??null,result.history?'سنجش سریع ۹۰ثانیه‌ای':'',result);
    openCoachTab('chat');
  }
  function showCoachTurns(after:string|null){
    return localTurns.filter(turn=>!renderedIds.has(turn.id)&&(turn.after===after||after===null&&!renderedIds.has(turn.after??''))).map(turn=>
      <div className="message-set" key={turn.id}>
        {turn.question&&<div className="message-with-copy message-with-copy--user">
          <article className="history-user"><p><BidiText text={turn.question}/></p></article>
          <CopyMessage text={turn.question}/>
        </div>}
        <div className="message-with-copy message-with-copy--assistant">
          <article className="history-answer">
            <p><BidiText text={turn.result.reply}/></p>
            <CoachWidgets widgets={turn.result.widgets} csrf={logoutCsrf??''} onNavigate={openCoachTab}
              onClarify={canUseCoach&&!coachBusy&&!busy&&!stoppable&&localTurns.at(-1)?.id===turn.id?reply=>void submitCoach(reply,undefined,undefined,turn.id):undefined}/>
          </article>
          <CopyMessage text={turn.result.reply}/>
        </div>
      </div>);
  }
  useEffect(()=>{
    if(currentCoachTab!=='chat'||!nearBottom.current)return;
    const pane=messageLog.current;
    if(pane)pane.scrollTop=pane.scrollHeight;
  },[coachTurns,currentCoachTab]);
  const context=useCoachContext(canLoadAccess?logoutCsrf:undefined,currentCoachTab,actionsRevision);

  const messagesFor=verifiedPage?threads[selected]:undefined;
  const renderedIds=new Set(messagesFor?.items.map(m=>m.id)??[]);
  const answers=new Map((messagesFor?.answers??[]).map(a=>[a.messageId,a.payload]));
  const selectedAttempts=verifiedPage?Object.values(attempts).filter(a=>a.viewId===selected):[];
  const connectionWarning=!sessionInvalidated&&(
    ['browser','capability','list','coach',`thread:${selected}`].some(source=>connectionFailures.has(source))||
    selectedAttempts.some(a=>!isTerminal(a.phase)&&(!a.live||a.live.state==='PENDING')&&
      connectionFailures.has(`status:${a.record.client_message_id}`)));
  const stoppable=selectedAttempts.find(a=>!isTerminal(a.phase)&&
    (liveMode?(!a.live||a.live.state==='PENDING'):a.phase==='sending'));
  const pendingDrafts=verifiedPage?[...new Set(Object.values(attempts).filter(a=>
    a.viewId.startsWith('draft:')&&!isTerminal(a.phase)).map(a=>a.viewId))]:[];
  const liveByMessage=new Map(selectedAttempts.filter(a=>a.messageId).map(a=>[a.messageId,a]));
  const lastUser=[...(messagesFor?.items??[])].reverse().find(m=>m.role==='user');
  const hasNewerTurn=selectedAttempts.some(a=>!a.retry&&(!a.messageId||!renderedIds.has(a.messageId)))||
    localTurns.some(turn=>!renderedIds.has(turn.id)&&turn.after===(lastUser?.id??null));
  const activeSidebar=conversationSidebar[selected];
  const activeFolder=activeSidebar?.folderId;
  const title=activeSidebar?.title??(list.items.find(c=>c.id===selected)??archive.items.find(c=>c.id===selected)??
    Object.values(folderPages).flatMap(page=>page.items).find(c=>c.id===selected))?.title??'دستیار هوشمند مالی';
  const activeSidebarRow=useRef<HTMLButtonElement>(null);
  useEffect(()=>{
    if(!activeFolder)return;
    let active=true;
    queueMicrotask(()=>{
      if(!active)return;
      setOpenFolders(old=>old[activeFolder]?old:{...old,[activeFolder]:true});
      void loadFolder(activeFolder);
    });
    return ()=>{active=false;};
  },[selected,activeFolder,loadFolder]);
  useEffect(()=>{
    if(!verifiedPage)return;
    const frame=requestAnimationFrame(()=>{
      setError('');
      setErrorCode(undefined);
    });
    return ()=>cancelAnimationFrame(frame);
  },[selected,verifiedPage]);
  useEffect(()=>{
    if(!activeFolder||!openFolders[activeFolder])return;
    const row=activeSidebarRow.current;
    const sidebar=row?.closest<HTMLElement>('.history-sidebar-scroll');
    if(!row||!sidebar)return;
    const rowBounds=row.getBoundingClientRect(),scrollBounds=sidebar.getBoundingClientRect();
    if(rowBounds.top<scrollBounds.top)sidebar.scrollTop+=rowBounds.top-scrollBounds.top;
    else if(rowBounds.bottom>scrollBounds.bottom)sidebar.scrollTop+=rowBounds.bottom-scrollBounds.bottom;
  },[activeFolder,openFolders,folderList]);
  function folderConversations(id:string){
    const items=(folderPages[id]?.items??[]).filter(item=>item.id!==selected||!activeSidebar||activeFolder===id);
    if(activeFolder!==id||items.some(item=>item.id===selected))return items;
    return [{id:selected,title:activeSidebar.title,state:'active',pinnedAt:activeSidebar.pinnedAt},...items];
  }
  const cardControls:CardControls={
    csrf:verifiedPage&&!sessionInvalidated?logoutCsrf:undefined,
    onAdd:()=>setActionsRevision(value=>value+1),
    onNavigate:openCoachTab,
  };
  useEffect(()=>{
    const sync=()=>{
      const hash=location.hash;
      if(hash==='#academy'){location.hash=academyHref('financial');return;}
      if((hash==='#academy/coach'||hash.startsWith('#academy/coach/'))){location.hash=hash.replace('#academy/coach','#coach');return;}
      if(hash==='#coach'||hash.startsWith('#coach/')){
        setLesson(coachLesson(hash));setCoachTab('chat');setMobileOpen(false);
        if(hash!=='#coach')requestAnimationFrame(()=>composerInput.current?.focus({preventScroll:true}));
        return;
      }
      if(!hash.startsWith('#academy/'))return;
      if(!panelEnabled('learning')){history.replaceState(history.state,'',location.pathname+location.search);setCoachTab('chat');return;}
      setLesson(undefined);
      setVisitedTabs(previous=>previous.has('learning')?previous:new Set([...previous,'learning']));
      setCoachTab('learning');setMobileOpen(false);
    };
    sync();window.addEventListener('hashchange',sync);
    return ()=>window.removeEventListener('hashchange',sync);
  },[]);

  function openCoachTab(tab:CoachTab,prepare?:()=>void,academyRoute=academyHref('financial'),keepDrawer=false){
    if(!coachNavTabs.includes(tab))return;
    if(panelSlots[tab].surface==='account'){switchCoachTab(tab,keepDrawer);return;}
    const leave=()=>{
      if(tab==='learning')location.hash=academyRoute;
      else if(location.hash.startsWith('#academy')||location.hash.startsWith('#coach'))history.replaceState(history.state,'',location.pathname+location.search);
      setLesson(undefined);setCoachTarget(undefined);
      if(tab==='assessment')setAssessmentNavigation(value=>value+1);
      prepare?.();switchCoachTab(tab,keepDrawer);};
    if(currentCoachTab==='assessment'&&assessmentExit.current)assessmentExit.current(leave);
    else leave();
  }
  function openFeaturedAssessment(key:FeaturedAssessment){
    if(key==='quick'){
      openCoachTab('assessment',()=>{if(canUseCoach)openOnboarding();});
    }else openCoachTab('assessment',()=>setCoachTarget(key));
  }
  function navigateStatus(tab:CoachTab){
    openCoachTab(tab,()=>{
      if(tab==='profile')requestAnimationFrame(()=>document.getElementById('coach-panel-profile')?.scrollTo({top:0}));
    });
  }
  function openPriority(){
    openCoachTab('assessment',()=>{
      setCoachTarget('priority');
      requestAnimationFrame(()=>document.getElementById('assessment-priority')?.scrollIntoView({block:'start'}));
    });
  }
  function exitFocus(){
    setMobileOpen(false);
    setFocus(false);
    if(currentCoachTab==='ledger')openCoachTab('profile');
  }
  useEffect(()=>{
    if(!focus&&currentCoachTab!=='ledger'&&!mobileOpen)return;
    const escape=(event:KeyboardEvent)=>{
      if(event.key!=='Escape'||event.defaultPrevented||document.querySelector('dialog[open]'))return;
      event.preventDefault();
      if(mobileOpen)setMobileOpen(false);
      else exitFocus();
    };
    document.addEventListener('keydown',escape);
    return ()=>document.removeEventListener('keydown',escape);
  },[focus,mobileOpen,currentCoachTab]);
  function switchCoachTab(tab:CoachTab,keepDrawer=false){
    if(!coachNavTabs.includes(tab))return;
    if(tab==='billing'||tab==='support'){
      setMobileOpen(false);
      if(tab==='billing'){setPlanOpen(true);planDialog.current?.showModal();}
      else{setSupportOpen(true);supportDialog.current?.showModal();}
      return;
    }
    if(panelSlots[tab].surface==='workspace'){
      window.location.assign('/workspace/'+tab);
      return;
    }
    if(!isPagePanel(tab))return;
    if(!keepDrawer)setMobileOpen(false);
    if(tab===currentCoachTab)return;
    const pane=messageLog.current;
    if(currentCoachTab==='chat'&&pane){
      scrollPositions.current.set(selected,pane.scrollTop);
      restoredPane.current=null;
    }
    setVisitedTabs(old=>old.has(tab)?old:new Set([...old,tab]));
    setCoachTab(tab);
  }
  useLayoutEffect(()=>{
    if(currentCoachTab!=='chat')return;
    const pane=messageLog.current;
    if(pane&&messagesFor&&restoredPane.current!==pane&&!scrollPositions.current.has(selected)){
      if(!rememberedScroll.current){
        try{
          const saved=JSON.parse(window.sessionStorage.getItem('coach-chat-scroll')??'null');
          if(saved?.id===selected&&Number.isFinite(saved.top)&&saved.top>=0&&Number.isSafeInteger(saved.count)&&
             saved.count>0&&saved.count<=1000)rememberedScroll.current=saved;
        }catch{/* Storage is optional. */}
      }
      const saved=rememberedScroll.current;
      if(saved?.id===selected){
        if(messagesFor.items.length<saved.count&&messagesFor.more&&messagesFor.next){
          void loadThread(selected,true,messagesFor.next);
          return;
        }
        scrollPositions.current.set(selected,saved.top);
        rememberedScroll.current=null;
      }
    }
    if(pane&&restoredPane.current!==pane&&(messagesFor||selected.startsWith('draft:'))){
      pane.scrollTop=scrollPositions.current.get(selected)??0;
      nearBottom.current=pane.scrollHeight-pane.clientHeight-pane.scrollTop<96;
      restoredPane.current=pane;
    }
    let finishedHere=false;
    for(const a of Object.values(attempts)){
      const done=a.live?.state==='READY'||a.phase==='answer_committed';
      const id=a.record.client_message_id;
      if(!done||seenReplies.current.has(id))continue;
      seenReplies.current.add(id);
      if(a.viewId===selected)finishedHere=true;
    }
    if(pane&&(jumpOnSend.current||(finishedHere&&nearBottom.current))){
      pane.scrollTop=pane.scrollHeight;
      nearBottom.current=true;
    }
    jumpOnSend.current=false;
  },[attempts,selected,messagesFor,currentCoachTab,loadThread]);
  function conversationRow(c:ConversationView){
    return <div className="conversation-row" key={c.id}><button ref={selected===c.id?activeSidebarRow:undefined} type="button"
          className={'nav-thread'+(selected===c.id?' is-current':'')}
          data-testid={'conversation-'+c.id}
          aria-current={selected===c.id?'page':undefined}
          aria-haspopup={logoutCsrf?'menu':undefined}
          aria-expanded={logoutCsrf?conversationMenu?.conversation.id===c.id:undefined}
          onPointerDown={()=>{suppressRowClick.current=null;}}
          onContextMenu={event=>{
            if(!logoutCsrf)return;
            event.preventDefault();
            if(longPressTimer.current!==undefined)suppressRowClick.current=event.currentTarget;
            cancelLongPress();
            if(suppressRowClick.current===event.currentTarget&&conversationMenu?.conversation.id===c.id)return;
            setConversationMenu({conversation:c,trigger:event.currentTarget,x:event.clientX,y:event.clientY});
          }}
          onKeyDown={event=>{
            if(!logoutCsrf||!(event.key==='ContextMenu'||(event.shiftKey&&event.key==='F10')))return;
            event.preventDefault();
            const rect=event.currentTarget.getBoundingClientRect();
            setConversationMenu({conversation:c,trigger:event.currentTarget,x:rect.right,y:rect.bottom});
          }}
          onTouchStart={event=>{
            cancelLongPress();
            if(!logoutCsrf||event.touches.length!==1)return;
            const trigger=event.currentTarget;
            const {clientX:x,clientY:y}=event.touches[0];
            longPressTimer.current=window.setTimeout(()=>{
              longPressTimer.current=undefined;
              suppressRowClick.current=trigger;
              setConversationMenu({conversation:c,trigger,x,y});
            },500);
          }}
          onTouchMove={cancelLongPress} onTouchEnd={cancelLongPress} onTouchCancel={cancelLongPress}
          onClick={event=>{
            if(event.detail!==0&&suppressRowClick.current===event.currentTarget)return;
            setConversationMenu(null);
            openCoachTab('chat',()=>setSelected(c.id),undefined,true);
          }}>
          <span className="nav-thread-text whitespace-normal! wrap-anywhere! overflow-visible! text-clip!">{c.pinnedAt&&<span className="conversation-pin" aria-label="سنجاق‌شده">◆ </span>}{c.title??'گفت‌وگو'}</span>
        </button>
        {logoutCsrf&&<button type="button" className="conversation-more"
          aria-label={'گزینه‌های '+(c.title??'گفت‌وگو')} aria-haspopup="menu"
          aria-expanded={conversationMenu?.conversation.id===c.id}
          onClick={event=>{
            const rect=event.currentTarget.getBoundingClientRect();
            setConversationMenu({conversation:c,trigger:event.currentTarget,x:rect.right,y:rect.bottom});
          }}>⋯</button>}
        </div>;
  }

  return <main className={'history-shell product-shell'+(sidebarCollapsed?' sidebar-collapsed':'')+
    (largerText?' product-large-text':'')+(focus?' focus-mode':'')} dir="rtl">
    <a href="#product-main" className="history-skip">
      رفتن به محتوای اصلی گفت‌وگو
    </a>
    <aside id="product-chat-sidebar" className={'history-sidebar nav-rail'+(mobileOpen?' is-mobile-open':'')}
      aria-label="فهرست گفتگوها">
      <div className="rail-content flex-1! min-h-0 justify-start! gap-2! overflow-y-auto! overflow-x-hidden!">
        <div className="history-brand flex! min-w-0 items-center gap-1">
          <Button variant="ghost" className="h-11 min-w-0 flex-1 justify-start gap-1.5 px-1 text-start"
            aria-label="دستیار هوشمند مالی، بازگشت به چت اصلی" title="بازگشت به چت اصلی" onClick={()=>openCoachTab('chat')}>
            <span className="advisor-mark shrink-0" aria-hidden="true"><i/><i/><i/></span>
            <strong className="rail-label min-w-0 whitespace-nowrap! text-sm! font-semibold!">دستیار هوشمند مالی</strong>
          </Button>
          {mobileOpen&&<Button variant="ghost" size="icon" className="size-11 shrink-0 border-0 shadow-none" aria-label="بستن سایدبار"
            onClick={()=>setMobileOpen(false)}><PanelRight size={19} strokeWidth={1.85} aria-hidden="true"/></Button>}
        </div>
        <div className="history-actions">
          <button type="button" className="nav-new-chat" onClick={newConversation}
            data-testid="create-conversation" aria-label="گفت‌وگوی تازه" title="گفت‌وگوی تازه" aria-describedby="product-runtime-capability" disabled={!verifiedPage||!canSend}>
            <Icon name="plus"/><span className="rail-label">گفت‌وگوی تازه</span>
          </button>
        </div>
        <div className="history-sidebar-scroll flex-none! h-[clamp(10rem,28dvh,18rem)]! min-w-0 pb-2">
        {logoutCsrf&&<details open className="conversation-folders">
          <summary className="nav-section-title">پوشه‌ها</summary>
          <button type="button" className="secondary" onClick={()=>{
            setFolderError('');setFolderEdit({action:'create',id:'',name:''});folderDialog.current?.showModal();
          }}>+ پوشهٔ جدید</button>
          {folderList.map(folder=><div key={folder.id}>
            <div className="conversation-row folder-row">
              <button type="button" className="nav-thread" aria-expanded={Boolean(openFolders[folder.id])}
                aria-controls={'folder-'+folder.id} onClick={()=>{
                  const open=!openFolders[folder.id];setOpenFolders(old=>({...old,[folder.id]:open}));
                  if(open)void loadFolder(folder.id);
                }}><span className="nav-thread-text whitespace-normal! wrap-anywhere! overflow-visible! text-clip!">{openFolders[folder.id]?'▾':'◂'} {folder.name} ({folder.activeCount.toLocaleString('fa-IR')})</span></button>
              <button type="button" className="conversation-more"
                aria-label={'گزینه‌های پوشهٔ '+folder.name} aria-haspopup="menu"
                aria-expanded={folderMenu?.folder.id===folder.id} onClick={event=>{
                  const trigger=event.currentTarget;
                  setFolderMenu(current=>current?.folder.id===folder.id?null:{folder,trigger});
                }}>⋯</button>

            </div>
            <div className="history-list folder-threads" id={'folder-'+folder.id} hidden={!openFolders[folder.id]}>
              {folderConversations(folder.id).map(conversationRow)}
              {folderPages[folder.id]?.more&&<button type="button" className="secondary conversation-load-more"
                onClick={()=>void loadFolder(folder.id,folderPages[folder.id].next)}>نمایش گفت‌وگوهای بیشتر</button>}
            </div>
          </div>)}
        </details>}
        <button type="button" className="nav-section-title conversation-list-toggle"
          aria-expanded={conversationListOpen} aria-controls="product-conversation-list"
          onClick={()=>{setConversationListOpen(open=>!open);setConversationMenu(null);cancelLongPress();}}>
          <span aria-hidden="true">{conversationListOpen?'▾':'◂'}</span>گفت‌وگوهای شما
        </button>
        <div id="product-conversation-list" hidden={!conversationListOpen}>
        {pendingDrafts.length>0&&<div className="history-list" aria-label="پرسش‌های در انتظار دریافت شناسهٔ گفتگو">
          {pendingDrafts.map(draft=><button type="button" key={draft}
            className={'nav-thread'+(selected===draft?' is-current':'')}
            onClick={()=>openCoachTab('chat',()=>setSelected(draft))}>
            <span className="nav-thread-text whitespace-normal! wrap-anywhere! overflow-visible! text-clip!">پرسش در انتظار ثبت سروری</span>
          </button>)}
        </div>}
        <p role="status" data-testid="history-state" className="history-state">
          {listState==='loading'?'در حال بارگذاری…':
          listState==='unauthorized'?'نشست پایان یافته است.':
          listState==='error'?'بازخوانی تاریخچه کامل نشد.':
          list.items.length===0?'هنوز گفت‌وگویی ثبت نشده است.':''}
        </p>
        <nav aria-label="مکالمات ثبت‌شده" className="history-list">
          {list.items.filter(item=>item.id!==selected||!activeFolder).map(conversationRow)}
        {list.more&&<button type="button" className="secondary conversation-load-more"
          onClick={()=>void loadList(true,list.next)}>نمایش گفت‌وگوهای بیشتر</button>}
        </nav>
        </div>
        </div>
        <CoachNavigation tabs={coachNavTabs} active={navigationActive} onNavigate={openCoachTab} compact={sidebarCollapsed&&!focus&&!mobileOpen}
          onBranchNavigate={tab=>openCoachTab(tab,undefined,undefined,mobileOpen)} onFeaturedAssessment={openFeaturedAssessment} activeAssessment={coachTarget} score={context?.score} learning={context?.learning} onCourseNavigate={href=>openCoachTab('learning',undefined,href)}/>
      </div>
      <div className="history-sidebar-bottom">
        {logoutCsrf&&listState==='ready'&&<ActiveSessions csrf={logoutCsrf} ref={sessionsDialog}/>}
        {logoutCsrf&&!sessionInvalidated?<>
          <div className="flex min-w-0 flex-wrap items-center gap-1">
          <button type="button" className="account-trigger min-w-11! flex-1 w-auto!" data-testid="sidebar-account" aria-label="حساب کاربری" title="حساب کاربری" ref={accountTrigger}
            aria-haspopup="menu" aria-expanded={accountMenu!==null}
            onClick={event=>{
              const rect=event.currentTarget.getBoundingClientRect();
              setAccountMenu(current=>current?null:{
                right:window.innerWidth-rect.right,bottom:window.innerHeight-rect.top+6,
              });
            }}><Icon name="account"/>
            <span className="account-identity rail-label">حساب کاربری</span></button>
          {canLoadAccess&&<BillingUsagePopover refreshKey={billingTitle} onManage={()=>openCoachTab('billing')}/>}
          </div>
          <ModalShell ref={logoutDialog} aria-labelledby="product-logout-title" dir="rtl">
            <h2 id="product-logout-title">از حساب کاربری خارج می‌شوید؟</h2>
            <form action="/api/auth/logout" method="post" onSubmit={()=>{
              const store=sessionStore();if(store){forgetCheckpoints(store);forgetCoachCheckpoints(store);}
            }}>
              <input type="hidden" name="csrf" value={logoutCsrf}/>
              <footer className="modal-actions">
                <button type="submit">بله، خروج</button>
                <button type="button" className="modal-dismiss" autoFocus onClick={()=>logoutDialog.current?.close()}>انصراف</button>
              </footer>
            </form>
          </ModalShell>
        </>:<Link href="/login" className="history-link">حساب کاربری</Link>}
      </div>
    </aside>
    {folderMenu&&<FolderMenu key={folderMenu.folder.id} anchor={folderMenu} onClose={closeFolderMenu} canCreate={canSend&&!sidebarBusy}
      onAction={action=>{
        const {folder,trigger}=folderMenu;
        trigger.focus({preventScroll:true});
        closeFolderMenu();
        if(action==='new'){void newConversationInFolder(folder.id);return;}
        setFolderError('');setFolderEdit({action,id:folder.id,name:folder.name});
        folderDialog.current?.showModal();
      }}/>}
    {accountMenu&&<div ref={accountPanel} className="account-menu" role="menu" dir="rtl"
      aria-label="منوی حساب کاربری" style={{right:accountMenu.right,bottom:accountMenu.bottom,
        maxHeight:`calc(100dvh - ${accountMenu.bottom+8}px)`}}
      onBlur={event=>{
        if(!event.currentTarget.contains(event.relatedTarget)&&event.relatedTarget!==accountTrigger.current)
          setAccountMenu(null);
      }}>
      <div className="account-menu-heading"><span className="account-avatar" aria-hidden="true">{avatar}</span>
        <span className="account-identity"><bdi>{displayName}</bdi><small>{billingTitle||'پلن و مصرف'}</small></span></div>
      <button type="button" role="menuitem" onClick={()=>accountAction(()=>openCoachTab('billing'))}>{coachTabs.billing}</button>
      <button type="button" role="menuitem" onClick={()=>accountAction(()=>personalDialog.current?.showModal())}>شخصی‌سازی</button>
      <button type="button" role="menuitem" onClick={()=>accountAction(()=>profileDialog.current?.showModal())}>پروفایل</button>
      <button type="button" role="menuitem" onClick={()=>openSettings('archive')}>تنظیمات</button>
      <Button variant="ghost" className="focus-toggle" role="menuitemcheckbox" aria-checked={focus}
        onClick={()=>{setAccountMenu(null);setFocus(!focus);setMobileOpen(false);}}><Icon name="focus"/> حالت تمرکز</Button>
      <hr/>
      <button type="button" role="menuitem" onClick={()=>accountAction(()=>openCoachTab('support'))}>{coachTabs.support}</button>
      <button type="button" role="menuitem" data-testid="sidebar-logout"
        onClick={()=>accountAction(()=>logoutDialog.current?.showModal())}>خروج از حساب کاربری</button>
    </div>}
    {canUseCoach&&logoutCsrf&&chatAssessmentPack&&<ChatAssessmentCard key={chatAssessmentPack}
      csrf={logoutCsrf} requestedPack={chatAssessmentPack} onClose={()=>setChatAssessmentPack(undefined)}
      onOpen={pack=>openCoachTab('assessment',()=>setCoachTarget(pack))}
      onComplete={()=>{setAssessmentRevision(value=>value+1);setActionsRevision(value=>value+1);}}/>}
    <UnifiedModal ref={planDialog} title="پلن و مصرف" onClose={()=>setPlanOpen(false)}>
      {planOpen&&(canLoadAccess&&logoutCsrf?<BillingPanel csrf={logoutCsrf} onUsage={value=>{if(!lost.current)setBillingTitle(value.plan.title);}}/>:
        <p>برای مشاهدهٔ پلن، وارد حساب کاربری شوید.</p>)}
    </UnifiedModal>
    <ModalShell ref={profileDialog} dir="rtl" aria-labelledby="account-profile-title">
      <header><h2 id="account-profile-title">پروفایل</h2>
      </header>
      <p>نام کاربری <bdi>{displayName}</bdi></p>
      <footer className="modal-actions"><button type="button" className="modal-dismiss" onClick={()=>profileDialog.current?.close()}>بستن</button></footer>
    </ModalShell>
    <ModalShell ref={personalDialog} dir="rtl" aria-labelledby="account-personal-title">
      <header><h2 id="account-personal-title">شخصی‌سازی</h2>
      </header>
      <label><input type="checkbox" checked={largerText} onChange={event=>setLargerText(event.target.checked)}/> متن درشت گفت‌وگو</label>
      <footer className="modal-actions"><button type="button" className="modal-dismiss" onClick={()=>personalDialog.current?.close()}>بستن</button></footer>
    </ModalShell>
    <ModalShell ref={settingsDialog} className="account-settings" dir="rtl"
      aria-labelledby="account-settings-title">
      <header><h2 id="account-settings-title">تنظیمات</h2>
      </header>
      <div className="settings-layout">
      <nav aria-label="بخش‌های تنظیمات">
        {(Object.keys(settingsTabs) as SettingsTab[]).map(tab=><button type="button" key={tab}
          aria-current={tab===settingsTab?'page':undefined} onClick={()=>chooseSettings(tab)}>{settingsTabs[tab]}</button>)}
      </nav>
      <div className="settings-content">
      {settingsTab==='sessions'&&<section><h3>نشست‌های فعال</h3>
        <button type="button" disabled={listState!=='ready'} onClick={()=>sessionsDialog.current?.open()}>مدیریت نشست‌ها</button>
      </section>}
      {settingsTab==='usage'&&<section className="grid gap-3">
        {canLoadAccess&&<BillingUsageSummary onUsage={value=>{if(!lost.current)setBillingTitle(value.plan.title);}}/>}
        <h3>مصرف روزانه</h3>
        {quota&&quota.limit!==null&&quota.remaining!==null?<div>
          <div>پرسش‌های استفاده‌شده <ShellProgress label="پرسش‌های استفاده‌شده" value={quota.limit-quota.remaining} max={Math.max(1,quota.limit)}/></div>
          <p><bdi>{quota.remaining.toLocaleString('fa-IR')}</bdi> از <bdi>{quota.limit.toLocaleString('fa-IR')}</bdi> پرسش باقی مانده است.</p>
        </div>:<p>{quota?'برای حساب شما سقف روزانه تعیین نشده است.':'سهمیهٔ روزانه در دسترس نیست.'}</p>}
      </section>}
      {settingsTab==='archive'&&<section aria-labelledby="archived-conversations-title">
        <h3 id="archived-conversations-title">گفت‌وگوهای آرشیوشده</h3>
        {archiveState==='loading'&&<p role="status">در حال بارگذاری…</p>}
        {archiveState==='error'&&<p role="status">بازخوانی آرشیو انجام نشد. <button type="button"
          onClick={()=>void loadArchive()}>تلاش مجدد</button></p>}
        {archiveState==='ready'&&!archive.items.length&&<p>گفت‌وگوی آرشیوشده‌ای وجود ندارد.</p>}
        <ul>{archive.items.map(item=><li key={item.id}>
          <button type="button" className="archived-conversation-title" data-testid={'archived-'+item.id}
            onClick={()=>{settingsDialog.current?.close();setSelected(item.id);openCoachTab('chat');}}>{item.title??'گفت‌وگو'}</button>
          <div className="archive-actions">
            <button type="button" disabled={sidebarBusy} onClick={()=>void changeSidebar(item,{action:'archive',value:false})}>
              خروج از آرشیو
            </button>
            <button type="button" disabled={deleting} onClick={()=>{
              setDeleteTarget(item);deleteDialog.current?.showModal();
            }}>حذف گفت‌وگو</button>
          </div>
        </li>)}</ul>
        {archive.more&&<button type="button" disabled={archiveState==='loading'}
          onClick={()=>void loadArchive(archive.next)}>نمایش گفت‌وگوهای آرشیوشدهٔ بیشتر</button>}
      </section>}
      </div>
      </div>
      <footer className="modal-actions"><button type="button" className="modal-dismiss" onClick={()=>settingsDialog.current?.close()}>بستن</button></footer>
    </ModalShell>
    <UnifiedModal ref={supportDialog} title="پشتیبانی" onClose={()=>setSupportOpen(false)}>
      {supportOpen&&<SupportContent csrf={canLoadAccess?logoutCsrf:undefined}/>}
    </UnifiedModal>
    {conversationMenu&&<div ref={menuPanel} className="conversation-context-menu" role="menu" dir="rtl"
      aria-label="گزینه‌های گفت‌وگو" style={{
        right:`clamp(8px, ${window.innerWidth-conversationMenu.x}px, 100vw - 10rem - 8px)`,
        top:`clamp(8px, ${conversationMenu.y}px, 100dvh - 10rem)`
      }}
      onBlur={event=>{if(!event.currentTarget.contains(event.relatedTarget))setConversationMenu(null);}}
      onKeyDown={event=>{
        if(event.key!=='Escape')return;
        event.preventDefault();
        conversationMenu.trigger.focus({preventScroll:true});
        setConversationMenu(null);
      }}>
      <button type="button" role="menuitem" disabled={sidebarBusy} onClick={()=>{
        const {conversation,trigger}=conversationMenu;
        trigger.focus({preventScroll:true});setConversationMenu(null);
        void changeSidebar(conversation,{action:'pin',value:!conversation.pinnedAt});
      }}>{conversationMenu.conversation.pinnedAt?'برداشتن سنجاق':'سنجاق کردن'}</button>
      <button type="button" role="menuitem" disabled={sidebarBusy} onClick={()=>{
        const {conversation,trigger}=conversationMenu;
        setRenameTarget(conversation);setRenameTitle(conversation.title??'');
        trigger.focus({preventScroll:true});setConversationMenu(null);
        renameDialog.current?.showModal();
      }}>تغییر نام</button>
      <button type="button" role="menuitem" disabled={sidebarBusy} onClick={()=>{
        const {conversation,trigger}=conversationMenu;
        trigger.focus({preventScroll:true});setConversationMenu(null);
        void changeSidebar(conversation,{action:'archive',value:true});
      }}>آرشیو کردن</button>
      <button type="button" role="menuitem" disabled={sidebarBusy} onClick={()=>{
        const {conversation,trigger}=conversationMenu;
        setMoveTarget(conversation);setMoveFolder('');
        trigger.focus({preventScroll:true});setConversationMenu(null);
        void refreshFolders();moveDialog.current?.showModal();
      }}>انتقال به پوشه</button>
      <button type="button" role="menuitem" onClick={()=>{
        setDeleteTarget(conversationMenu.conversation);
        conversationMenu.trigger.focus({preventScroll:true});
        setConversationMenu(null);
        deleteDialog.current?.showModal();
      }}>حذف گفت‌وگو</button>
    </div>}
    <ModalShell ref={folderDialog} aria-labelledby="folder-dialog-title" dir="rtl">
      <form onSubmit={event=>{event.preventDefault();void saveFolder();}}>
        <h2 id="folder-dialog-title">{folderEdit.action==='create'?'پوشهٔ جدید':
          folderEdit.action==='rename'?'تغییر نام پوشه':'حذف پوشه'}</h2>
        {folderEdit.action==='delete'?<p>گفت‌وگوهای «{folderEdit.name}» حذف نمی‌شوند و به فهرست عمومی برمی‌گردند.</p>:
          <label>نام پوشه <input autoFocus required value={folderEdit.name} maxLength={120}
            onChange={event=>setFolderEdit(old=>({...old,name:event.target.value}))}/></label>}
        {folderError&&<p role="alert">{folderError}</p>}
        <footer className="modal-actions">
          <button type="submit" disabled={sidebarBusy||(folderEdit.action!=='delete'&&!folderEdit.name.trim())}>
            {folderEdit.action==='delete'?'حذف پوشه':'ذخیره'}</button>
          <button type="button" className="modal-dismiss" onClick={()=>folderDialog.current?.close()}>انصراف</button>
        </footer>
      </form>
    </ModalShell>
    <ModalShell ref={moveDialog} aria-labelledby="move-folder-title" dir="rtl">
      <form onSubmit={event=>{
        event.preventDefault();
        if(moveTarget)void changeSidebar(moveTarget,{action:'move',value:moveFolder||null});
      }}>
        <h2 id="move-folder-title">انتقال به پوشه</h2>
        <label>پوشهٔ مقصد <select value={moveFolder} onChange={event=>setMoveFolder(event.target.value)}>
          <option value="">خارج از پوشه</option>
          {folderList.map(folder=><option key={folder.id} value={folder.id}>{folder.name}</option>)}
        </select></label>
        <footer className="modal-actions">
          <button type="submit" disabled={sidebarBusy}>انتقال</button>
          <button type="button" className="modal-dismiss" onClick={()=>moveDialog.current?.close()}>انصراف</button>
        </footer>
      </form>
    </ModalShell>
    <ModalShell ref={renameDialog} className="conversation-rename" aria-labelledby="rename-thread-title">
      <form onSubmit={event=>{
        event.preventDefault();
        const title=renameTitle.trim();
        if(renameTarget&&title&&[...title].length<=120)
          void changeSidebar(renameTarget,{action:'rename',value:title});
      }}>
        <h2 id="rename-thread-title">تغییر نام گفت‌وگو</h2>
        <label>عنوان <input autoFocus value={renameTitle} onChange={event=>setRenameTitle(event.target.value)} required/></label>
        <footer className="modal-actions">
          <button type="submit" disabled={sidebarBusy||!renameTitle.trim()||[...renameTitle.trim()].length>120}>ذخیره</button>
          <button type="button" className="modal-dismiss" onClick={()=>renameDialog.current?.close()}>انصراف</button>
        </footer>
      </form>
    </ModalShell>
    <ModalShell ref={deleteDialog} aria-labelledby="delete-thread-title">
      <h2 id="delete-thread-title">این گفت‌وگو حذف شود؟</h2>
      <footer className="modal-actions">
        <button type="button" disabled={deleting} onClick={()=>void confirmDelete()}>حذف گفت‌وگو</button>
        <button type="button" className="modal-dismiss" autoFocus onClick={()=>deleteDialog.current?.close()}>انصراف</button>
      </footer>
    </ModalShell>
    <section className="history-main" aria-labelledby="product-main">
      <header className="history-heading workspace-heading flex-wrap min-w-0">
        <Button variant="ghost" size="icon" className="size-11 shrink-0 border-0 shadow-none"
          aria-label={railOpen?'بستن سایدبار':'باز کردن سایدبار'} title={railOpen?'بستن سایدبار':'باز کردن سایدبار'} aria-controls="product-chat-sidebar"
          aria-expanded={railOpen} onClick={toggleSidebar}><PanelRight size={20} strokeWidth={1.85} aria-hidden="true"/></Button>
        {(focus||currentCoachTab==='ledger')&&<Button variant="outline" className="min-h-11 shrink-0 gap-1.5 whitespace-nowrap" onClick={exitFocus}>
          <Minimize2 size={17} strokeWidth={1.85} aria-hidden="true"/> خروج از حالت تمرکز
        </Button>}
        <h1 id="product-main" tabIndex={-1} className="workspace-title-hidden">
          {currentCoachTab==='chat'?title:coachTabs[currentCoachTab]}
        </h1>
        <CoachContextStrip context={context} onNavigate={navigateStatus} onPriority={openPriority}/>
      </header>
      {panelSections.map(section=>
        coachNavTabs.includes(section)&&
        (section==='enrichment'||section==='qa-bank'||section==='ledger'?currentCoachTab===section:visitedTabs.has(section))&&<section key={section} id={'coach-panel-'+section} className="coach-scroll"
          hidden={currentCoachTab!==section} aria-label={coachTabs[section]}>
          <div className="coach-panel"><CoachPanel key={section+':'+(section===currentCoachTab?coachTarget??'':'')+':'+(section==='actions'?actionsRevision:section==='assessment'?assessmentRevision+':'+assessmentNavigation:'')}
            section={section} exitGuard={assessmentExit} hasAssessment={context?.hasAssessment} priorityTitle={context?.priority.title} accountName={accountName}
            target={section===currentCoachTab?coachTarget:undefined} onChatAssessment={pack=>openCoachTab('chat',()=>setChatAssessmentPack(pack))} onLessonLink={link=>openCoachTab(link.section,()=>setCoachTarget(link.code))}
            csrf={verifiedPage&&!sessionInvalidated?logoutCsrf:undefined}/></div>
        </section>)}
      <div id="coach-panel-chat" className="coach-chat-panel" hidden={currentCoachTab!=='chat'}>
      <div className="history-feedback">
        {capabilityState==='ready'&&!liveMode&&<p className="history-note" data-testid="educational-boundary">
          شواهد بازیابی فنی به‌تنهایی پاسخ یا توصیهٔ مالی تأییدشده نیستند.
          در این نسخه تولید پاسخ و پیوند استناد از مشاهدات بازیابی فعال نیست.
        </p>}
        <p id="product-runtime-capability" role="status" className="history-note" data-testid="app-runtime-capability">
          {capabilityState==='loading'
            ?'در حال بررسی قابلیت اجرای پرسش از سرور…'
            :capabilityState==='unavailable'
            ?connectionWarning?'':'قابلیت ارسال از سرور قابل تأیید نیست.'
            :runtimeCapability.send_mode==='DISABLED'
            ?'برنامه در حالت بدون موتور فعال است؛ تاریخچه قابل مشاهده است، اما ارسال پرسش و تولید پاسخ غیرفعال است.'
            :liveMode?'':
            'فقط ثبت و بازیابی فنی NO_DISPATCH_ONLY مجاز است؛ تولید پاسخ و موتور زنده فعال نیست.'}
        </p>
      {listState==='unauthorized'&&<p role="alert" data-testid="history-login-required" data-error-code="QUOTA_OR_SESSION_EXPIRED">
        نشست پایان یافته است. برای مشاهدهٔ گفت‌وگوها دوباره <Link href="/login">وارد حساب شوید</Link>.
      </p>}
      {error&&<p className="history-error" role="alert" data-error-code={errorCode}>{error}</p>}
      {canUseCoach&&Boolean(restoredCoachPending[selected]?.length)&&<p role="status" className="text-sm text-muted-foreground"
        data-testid="coach-recovery-pending">نتیجهٔ پرسش قبلی هنوز مشخص نیست. برای تلاش مجدد، همان پرسش یا همان ابزار را انتخاب کنید. وضعیت درخواست قبلی نیز پیگیری می‌شود.
        {!coachBusy&&<Button type="button" variant="outline" onClick={()=>stopSavedCoach(restoredCoachPending[selected][0])}>توقف درخواست قبلی</Button>}</p>}
      {canUseCoach&&coachNotices[selected]&&<p role="status" className="text-sm text-muted-foreground">{coachNotices[selected]}</p>}
      {canUseCoach&&coachFailures[selected]&&<div className="text-sm text-destructive" role="alert"
        data-testid="coach-turn-error" data-error-code={coachFailures[selected].code}>{coachFailures[selected].label}
        {coachFailures[selected].retry&&!coachBusy&&!busy&&<Button variant="outline" type="button" onClick={()=>{
          const retry=coachFailures[selected]?.retry;if(retry)void submitCoach(retry.question,retry.tool,retry.lesson,retry.clarificationMessage);
        }}>تلاش مجدد</Button>}
        {coachFailures[selected].key&&!coachBusy&&<Button type="button" variant="outline" onClick={()=>{const key=coachFailures[selected]?.key;if(key)stopSavedCoach(key);}}>توقف درخواست</Button>}
      </div>}
      {connectionWarning&&<p role="status" className="text-sm text-muted-foreground" data-testid="chat-connection-warning" data-error-code="NETWORK_OFFLINE">
        {CHAT_CONNECTION_MESSAGE}
      </p>}
      {!connectionWarning&&(listWarning||threadWarning===selected||listState==='error')&&<p role="status"
        data-testid="history-owner-revalidation-required" className="history-note history-read-warning" data-error-code="TEMPORARY_UNAVAILABLE">
        بازخوانی گفت‌وگو موقتاً انجام نشد.{' '}
        <button type="button" onClick={()=>void refreshHistory(true)}>تلاش مجدد</button>
      </p>}
      </div>
      <div key={selected} ref={messageLog} className="history-message-pane" onScroll={e=>{
        const pane=e.currentTarget;
        if(currentCoachTab==='chat'&&restoredPane.current===pane){
          scrollPositions.current.set(selected,pane.scrollTop);
          if(messagesFor?.items.length){
            try{
              window.sessionStorage.setItem('coach-chat-scroll',JSON.stringify({
                id:selected,top:pane.scrollTop,count:messagesFor.items.length,
              }));
            }catch{/* Storage is optional. */}
          }
        }
        nearBottom.current=pane.scrollHeight-pane.clientHeight-pane.scrollTop<96;
      }}>
      <div className="history-messages" role="log" aria-label="پیام‌های گفت‌وگوی انتخاب‌شده" aria-live="polite">
        {!messagesFor&&!selectedAttempts.length&&!localTurns.length&&listState!=='unauthorized'&&
          (canSend?<ChatWelcome context={context} onOnboarding={canUseCoach?openOnboarding:undefined} onPrompt={prompt=>setDrafts(all=>({...all,[selected]:prompt}))}/>:
            <p className="history-empty">برای مشاهدهٔ پیام‌ها گفت‌وگویی از فهرست باز کنید.</p>)}
        {showCoachTurns(null)}
        {(messagesFor?.items??[]).map(m=>{
          const liveAnswer=messagesFor?.liveAnswers[m.id];
          const coachAnswer=messagesFor?.coachAnswers[m.id];
          const attempt=liveByMessage.get(m.id);
          const retry=canSend&&!coachFailures[selected]&&!coachBusy&&!busy&&!hasNewerTurn&&!messagesFor?.more&&m.id===lastUser?.id?()=>void submitQuestion(m.text,m.id):undefined;
          const answer=answers.get(m.id);
          const copy=m.role==='user'?m.text:answer&&isVerifiedLiveAnswer(answer)?answer.answer_text:null;
          return <Fragment key={m.id}>
            <div className={'message-with-copy message-with-copy--'+m.role}>
              <article data-testid={'history-message-'+m.id}
                className={m.role==='user'?'history-user':'history-answer'}>
                {m.role==='user'?<p className="history-message-text"><BidiText text={m.text}/></p>:
                  answer?<AnswerPanel showCitations={responseDisplay.showCitations} answer={answer}/>:
                  <p role="status" className="history-note">پاسخ فاقد شاهد معتبر است؛ محتوای آن نمایش داده نمی‌شود.</p>}
              </article>
              {copy&&<CopyMessage text={copy}/>}
            </div>
            {m.role==='user'&&coachAnswer&&<div className="message-with-copy message-with-copy--assistant">
              <article className="history-answer"><p><BidiText text={coachAnswer.reply}/></p>
                <CoachWidgets widgets={coachAnswer.widgets} csrf={logoutCsrf??''} onNavigate={openCoachTab}
                  onClarify={canUseCoach&&!coachBusy&&!busy&&!stoppable&&!hasNewerTurn&&m.id===lastUser?.id?reply=>void submitCoach(reply,undefined,undefined,m.id):undefined}/>
              </article><CopyMessage text={coachAnswer.reply}/>
            </div>}
            {m.role==='user'&&!coachAnswer&&liveMode&&(locallyStoppedMessages.has(m.id)
              ?<p role="status" className="history-note">ارسال توسط شما متوقف شد.</p>:
              attempt?.retry?<LiveProgress responseDisplay={responseDisplay} attempt={attempt} onRetry={retry} {...cardControls}/>:
              liveAnswer?<LiveAnswer responseDisplay={responseDisplay} result={liveAnswer} onRetry={retry} responseMs={attempt?.responseMs} {...cardControls}/>:
              attempt?<LiveProgress responseDisplay={responseDisplay} attempt={attempt} onRetry={retry} {...cardControls}/>:
              <article className="history-answer">
                <p role="status" className="history-note">برای این پرسش نتیجه‌ای در تاریخچه ثبت نشده است.</p>
              </article>)}
            {m.role==='user'&&showCoachTurns(m.id)}
          </Fragment>;
        })}
        {liveMode&&selectedAttempts.filter(a=>!a.messageId||!renderedIds.has(a.messageId)).map(a=>
          <Fragment key={a.record.client_message_id}>
            {a.question&&<div className="message-with-copy message-with-copy--user"><article className="history-user"><p className="history-message-text"><BidiText text={a.question}/></p></article><CopyMessage text={a.question}/></div>}
            {a.question&&<LiveProgress responseDisplay={responseDisplay} attempt={a} {...cardControls}/>}
          </Fragment>)}
        {capabilityState==='ready'&&!liveMode&&selectedAttempts.map(a=><article key={a.record.client_message_id}
          className="history-answer product-attempt"
          data-testid={'attempt-'+a.record.client_message_id}>
          {a.question&&(!a.messageId||!renderedIds.has(a.messageId))&&
            <p className="history-message-text"><BidiText text={a.question}/></p>}
          <p role="status" className="history-note">{phaseLabel(a)}</p>
          {a.engine&&<section className="history-note"
            data-testid={'engine-status-'+a.record.client_message_id}
            aria-label="وضعیت فنی همین درخواست">
            <p role="status">{engineLabel(a.engine)}</p>
            {a.engine.state==='CONTEXT_READY'&&<p>
              شواهد بازیابی‌شده: {a.engine.top10Count}، تعداد تولید پاسخ: {a.engine.generationCalls}
            </p>}
            <p>این گزارش فنی پاسخ مدل یا استناد قابل‌نمایش نیست.</p>
          </section>}
          {responseDisplay.showCitations&&!liveMode&&a.attemptId&&<RetrievedSourcesPanel
            receipt={a.sources} unavailable={a.sourcesUnavailable}/>}
          {a.engineUnavailable&&<p role="status" className="history-note">
            وضعیت فنی جداگانه در دسترس نیست؛ فقط وضعیت اصلی پیگیری می‌شود.
          </p>}
          {a.phase==='answer_committed'&&a.answer&&
            !renderedIds.has(a.answer.message_id)&&<AnswerPanel showCitations={responseDisplay.showCitations} answer={a.answer}/>}
          {a.phase==='invalid_answer'&&<p className="history-note">
            محتوای دریافت‌شده از منبع آزمایشی قابل ارائه نیست.
          </p>}
        </article>)}
        {activeCoachPending&&<div className="message-set" data-testid="coach-pending">
          {activeCoachPending.question&&<div className="message-with-copy message-with-copy--user"><article className="history-user">
            <p className="history-message-text"><BidiText text={activeCoachPending.question}/></p>
          </article><CopyMessage text={activeCoachPending.question}/></div>}
          {activeCoachPending.stopping?<p role="status" className="history-note">در حال تأیید توقف…</p>:<ResponseWaiting started={activeCoachPending.started} stageSeconds={responseDisplay.stageSeconds}/>}
        </div>}
        {messagesFor?.more&&<button type="button" className="secondary"
          data-testid="more-messages"
          onClick={()=>void loadThread(selected,true,messagesFor.next)}>
          پیام‌های بیشتر
        </button>}
      </div>
      </div>
      {listState!=='unauthorized'&&<form className="history-compose" onSubmit={e=>void submit(e)}>
        {canUseCoach&&<CoachQuickActions disabled={coachBusy||busy||Boolean(stoppable)} onPick={(tool,title)=>{
          if(tool==='record'){setDrafts(current=>({...current,[selected]:'درآمدم شد '}));composerInput.current?.focus();}
          else void submitCoach(title,tool);
        }}/>}
        {lesson&&<div className="composer-meta"><span className="coach-chip">زمینهٔ گفت‌وگو: درس یا دورهٔ انتخاب‌شده</span></div>}
        <div className="composer-meta">
        {liveMode&&listState==='ready'&&quota?.limit!=null&&<p className="history-note" data-testid="daily-quota">
          <bdi>{quota.remaining.toLocaleString('fa-IR')}</bdi> از <bdi>{quota.limit.toLocaleString('fa-IR')}</bdi> پرسش روزانه باقی‌مانده
        </p>}
        <Link href="/login" className={'composer-account'+(sidebarCollapsed?' is-sidebar-collapsed':'')}>
          حساب کاربری و خروج امن
        </Link>
        </div>
        {stopNotice&&<p role="status" className="history-note">ارسال توسط شما متوقف شد.</p>}
        <label htmlFor="product-question" className="sr-only">پرسش فارسی</label>
        <div className="composer">
          <textarea ref={composerInput} id="product-question" rows={2} data-testid="history-question"
            aria-describedby="product-runtime-capability"
            value={drafts[selected]??''} disabled={busy||coachBusy||!verifiedPage||!canSend}
            onKeyDown={sendOnEnter}
            onChange={e=>setDrafts(all=>({...all,[selected]:e.target.value}))}
            placeholder="سؤال خود را به فارسی بنویسید…"/>
          {verifiedPage&&<button type="button" className="secondary" onClick={()=>{
            openCoachTab('profile');
            window.setTimeout(()=>document.getElementById('document-ingestion')?.scrollIntoView({block:'start'}),75);
          }}>بارگذاری سند</button>}
          {activeCoachPending?<Button type="button" variant="outline" data-testid="coach-stop" disabled={activeCoachPending.stopping}
            aria-label="توقف ارسال مربی" onClick={()=>{const pending=coachPending.current.get(selected);if(pending)void stopCoach(pending);}}>■ توقف</Button>:stoppable?<button type="button" className="secondary" data-testid="history-stop"
            aria-label="توقف ارسال" onClick={()=>stopAttempt(stoppable)}>■ توقف</button>:
          <button type="submit" className="primary" data-testid="history-send"
            aria-describedby="product-runtime-capability"
            disabled={!verifiedPage||!canSend||busy||coachBusy||(liveMode&&selectedAttempts.some(a=>
              !isTerminal(a.phase)&&(!a.live||a.live.state==='PENDING')))||!(drafts[selected]??'').trim()}>{restoredCoachPending[selected]?.length?'تلاش مجدد پرسش قبلی':'ارسال پرسش'}</button>}
        </div>
      </form>}
      </div>
      {canUseCoach&&logoutCsrf&&<OnboardingWizard csrf={logoutCsrf} auto={currentCoachTab==='chat'&&context?.hasSnapshot===false}
        dialogRef={onboarding} onComplete={welcome} conversationId={selected.startsWith('draft:')?null:selected}/>}
      <CoachNavigation mobile tabs={coachNavTabs} active={navigationActive} onNavigate={openCoachTab}
        onOpenMore={()=>setMobileOpen(value=>!value)} drawerId="product-chat-sidebar" drawerOpen={mobileOpen}/>
    </section>
  </main>;
}
