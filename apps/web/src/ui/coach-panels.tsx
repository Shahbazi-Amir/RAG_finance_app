'use client';

import {useEffect,useId,useLayoutEffect,useRef,useState,type FormEvent} from 'react';
import {api,type CoachCard,type ChatUiCard} from '../history/client';
import {tomanLabel} from './money-field';
import {BidiText} from './answer-markdown';
import {MyReviews} from './review-panels';
import {UnifiedModal,ModalActions} from './unified-modal';
import {SectionGuideCard} from './section-guide-card';
import {persianError as requestError} from './persian-errors';
import {DocumentPanel} from './document-panel';
import {EditSection,MemarChatCard,MemarProfile,WorksheetPanel} from './memar-panels';
import {RadarWheelChart,type RadarResult} from './RadarWheelChart';
export {BidiText} from './answer-markdown';

export const coachTabs={
  chat:'چت',
  profile:'داشبورد مالی من',
  assessment:'آزمون‌ها و ارزیابی',
  actions:'برنامه اقدام و کاربرگ‌ها',
  admin:'مدیریت و گزارش HR',
  hr:'گزارش سازمانی HR',
  specialist:'کارتابل متخصص',
} as const;
export type CoachTab=keyof typeof coachTabs;
const financialTabs=['profile','assessment','actions'] as const;
type NavigationProps={tabs:CoachTab[];active:CoachTab;onNavigate:(tab:CoachTab)=>void};

export function CoachNavigation({tabs,active,onNavigate,score,mobile=false}:NavigationProps&{
  score?:number;mobile?:boolean;
}){
  if(mobile)return <nav className="mobile-nav" aria-label="ناوبری اصلی">
    {(['chat',...financialTabs] as const).map((tab,index)=><button type="button" key={tab}
      aria-current={active===tab?'page':undefined} onClick={()=>onNavigate(tab)}>
      {['چت','داشبورد','آزمون','اقدام‌ها'][index]}
    </button>)}
  </nav>;
  const railTabs=([...financialTabs,'specialist','admin','hr'] as const).filter(tab=>
    tabs.includes(tab)&&(tab!=='hr'||!tabs.includes('admin')));
  return <nav className="rail-nav" aria-label="ناوبری مالی">
    {railTabs.map(tab=><button type="button" key={tab} aria-current={active===tab?'page':undefined}
      onClick={()=>onNavigate(tab)}>
      {tab==='hr'?coachTabs.admin:coachTabs[tab]}
      {tab==='profile'&&<span className="coach-chip" aria-label="امتیاز سلامت">
        <bdi dir="ltr">{score?.toLocaleString('fa-IR')??'—'}</bdi>
      </span>}
    </button>)}
  </nav>;
}

type ContextTask=ActionTask&{created_at:string;completed_at:string|null};
export function useCoachContext(identity:string|undefined,tab:CoachTab,revision:number){
  const [context,setContext]=useState<{identity:string;score?:number;tasks?:ContextTask[];hasAssessment?:boolean;priority:FinancialPriority}>();
  useEffect(()=>{
    if(!identity)return;
    const owner=identity;
    const controller=new AbortController();
    let version=0;
    async function refresh(){
      const request=++version;
      const [profile,actions,assessments,financialDetails]=await Promise.allSettled([
        coachApi<ProfileData>('profile','GET',undefined,undefined,controller.signal),
        coachApi<{items:ContextTask[]}>('actions','GET',undefined,undefined,controller.signal),
        coachApi<{items:PackCard[]}>('assessments/packs','GET',undefined,undefined,controller.signal),
        coachApi<{summary:{three_funds:{emergency_target:string;is_emergency_complete:boolean}}|null}>(
          'profile/memar-summary','GET',undefined,undefined,controller.signal),
      ]);
      if(controller.signal.aborted||request!==version)return;
      const financial=profile.status==='fulfilled'?profile.value:undefined;
      const packs=assessments.status==='fulfilled'?assessments.value.items.filter(isCatalogPack):[];
      const reserve=financialDetails.status==='fulfilled'?financialDetails.value.summary?.three_funds:undefined;
      setContext({identity:owner,score:financial?.snapshot?.computed_metrics.score,
        priority:currentPriority(financial,reserve,packs),hasAssessment:packs.some(pack=>pack.latest_result),
        tasks:actions.status==='fulfilled'?actions.value.items:undefined});
    }
    void refresh();
    window.addEventListener('coach-context-updated',refresh);
    window.addEventListener('focus',refresh);
    return ()=>{
      controller.abort();
      window.removeEventListener('coach-context-updated',refresh);
      window.removeEventListener('focus',refresh);
    };
  },[identity,tab,revision]);
  return identity&&context?.identity===identity?context:undefined;
}

export function CoachContextStrip({context,onNavigate}:{
  context:ReturnType<typeof useCoachContext>;onNavigate:(tab:CoachTab)=>void;
}){
  const tasks=context?.tasks;
  const priority=context?.priority??firstPriority;
  const cutoff=Date.now()-7*24*60*60*1000;
  const weekly=tasks?.filter(task=>Date.parse(task.created_at)>=cutoff||Date.parse(task.completed_at??'')>=cutoff);
  const completed=weekly?.filter(task=>task.is_completed).length;
  return <div className="context-strip" aria-label="خلاصهٔ وضعیت مالی">
    <button className="coach-chip" type="button" onClick={()=>onNavigate('profile')}>
      سلامت · {context?.score?.toLocaleString('fa-IR')??'—'}
    </button>
    <button className="coach-chip" type="button" onClick={()=>onNavigate(priority.tab)} title={priority.title}>
      اولویت فعلی · <BidiText text={priority.title}/>
    </button>
    <button className="coach-chip" type="button" onClick={()=>onNavigate('actions')}>
      اقدام‌های هفته · {completed?.toLocaleString('fa-IR')??'—'} از {weekly?.length.toLocaleString('fa-IR')??'—'}
    </button>
  </div>;
}

export function ChatWelcome({context,onPrompt}:{
  context:ReturnType<typeof useCoachContext>;onPrompt:(prompt:string,choice:string)=>void;
}){
  const suggestions=[
    ['funds',context?.score!==undefined?'تحلیل سه صندوق من':'شروع مدل سه‌صندوقی',
      context?.score!==undefined?'وضعیت سه صندوق من را بررسی کن.':'برای شروع مدل سه‌صندوقی چه اطلاعاتی لازم است؟'],
    ['actions',context?.tasks?.some(task=>!task.is_completed)?'مرور اقدام‌های باز':'برنامهٔ اقدام این هفته',
      'اقدام‌های مالی این هفته را با توجه به وضعیت من مرور کن.'],
    ['purchase','ارزیابی یک خرید جدید','می‌خواهم یک خرید جدید را با فیلتر خرید بررسی کنم.'],
    ...(context?.hasAssessment?[['assessment','مرور نتیجهٔ آزمون','آخرین نتیجهٔ ارزیابی مالی من را تفسیر کن.']]:
      context?.score!==undefined?[['health','سلامت مالی من','وضعیت سلامت مالی من را بررسی کن.']]:[]),
  ];
  return <section className="chat-welcome">
    <h2>به دستیار هوشمند مالی خوش آمدید</h2>
    <div className="coach-controls">{suggestions.map(([choice,label,prompt])=><button key={choice}
      type="button" className="coach-chip" onClick={()=>onPrompt(prompt,choice)}>{label}</button>)}</div>
  </section>;
}

export function financialDisplayLabel(value:string){
  return value.replace(/معمار[\s\u200c]+عمارت/g,'مدیریت مالی');
}

type CoachSection=Exclude<CoachTab,'chat'|'admin'|'hr'|'specialist'>;

const number=new Intl.NumberFormat('fa-IR',{maximumFractionDigits:2});
const ratioFormat=new Intl.NumberFormat('fa-IR',{style:'percent',maximumFractionDigits:1});
const percent=(value:number)=>ratioFormat.format(value).replace(/\u200e/g,'');

export function ChatUiCards({cards,onNavigate,onAdd,csrf}:{
  cards:readonly ChatUiCard[];onNavigate?:(tab:CoachTab)=>void;onAdd?:()=>void;csrf?:string;
}){
  const [actionState,setActionState]=useState<'idle'|'pending'|'saved'|'failed'>('idle');
  const [savedTask,setSavedTask]=useState<ActionTask>();

  async function add(card:Extract<ChatUiCard,{kind:'action_30d'}>){
    if(!csrf||actionState==='pending'||actionState==='saved')return;
    setActionState('pending');
    try{
      const result=await api('actions','POST',{title:card.title,category:card.category,priority:'medium',source:'chat'},undefined,csrf) as {items:ActionTask[]};
      setSavedTask(result.items[0]);
      setActionState('saved');
      onAdd?.();
    }catch{setActionState('failed');}
  }

  async function toggleSavedTask(){
    if(!csrf||!savedTask||actionState==='pending')return;
    setActionState('pending');
    try{
      const data=await api('actions/'+savedTask.id,'PATCH',{is_completed:!savedTask.is_completed},undefined,csrf) as {item:ActionTask};
      setSavedTask(data.item);setActionState('saved');onAdd?.();
    }catch{setActionState('failed');}
  }

  return <div dir="rtl" data-testid="chat-ui-cards">
    {cards.map(card=>{
      if(card.kind==='financial_health'){
        const rows=[
          ['نسبت قسط به درآمد',card.dti==null?null:percent(card.dti)],
          ['نرخ پس‌انداز',card.savings_rate==null?null:percent(card.savings_rate)],
          ['پوشش اضطراری',card.emergency_coverage_months==null?null:number.format(card.emergency_coverage_months)+' ماه'],
          ['امتیاز سلامت مالی',card.score==null?null:number.format(card.score)],
          ['کسری هدف پس‌انداز',card.savings_shortfall_toman?number.format(BigInt(card.savings_shortfall_toman))+' تومان':null],
        ];
        return <section key={card.kind} className="coach-result" dir="rtl">
          <strong>{card.origin==='message'?'شاخص‌های این پیام':'شاخص‌های پروفایل مالی'}</strong>
          {card.status&&<Status status={card.status}/>}
          <dl className="coach-metrics">
            {rows.map(([label,value])=>value!==null&&<div key={label}><dt>{label}</dt><dd><BidiText text={value}/></dd></div>)}
          </dl>
          {rows.every(([,value])=>value===null)&&!card.status&&<span>شاخص قابل محاسبه نیست.</span>}
          {onNavigate&&<button type="button" className="secondary" onClick={()=>onNavigate('profile')}>وضعیت مالی من</button>}
        </section>;
      }
      if(card.kind==='capability_ladder')return <section key={card.kind} className="coach-result" dir="rtl">
        <strong>پلکان توانمندی مالی</strong>
        <dl><dt>برآورد پلهٔ فعلی</dt><dd><BidiText text={card.current}/></dd>
          {card.next&&<><dt>پلهٔ بعدی</dt><dd><BidiText text={card.next}/></dd></>}
          <dt>اولویت آموزشی</dt><dd><BidiText text={card.focus}/></dd>
        </dl>
        {onNavigate&&<button type="button" className="secondary" onClick={()=>onNavigate('assessment')}>رفتن به آزمون</button>}
      </section>;
      if(card.kind!=='action_30d')return <MemarChatCard key={card.kind} card={card} csrf={csrf}
        onProfile={onNavigate?()=>onNavigate('profile'):undefined}/>;
      return <section key={card.kind} className="coach-result" dir="rtl">
        <strong>اقدام پیشنهادی <bdi dir="ltr">۳۰</bdi>روزه</strong>
        {savedTask?<label className="coach-choice">
          <input type="checkbox" checked={savedTask.is_completed} disabled={actionState==='pending'}
            onChange={()=>void toggleSavedTask()}/><BidiText text={card.title}/>
        </label>:<span><BidiText text={card.title}/></span>}
        {csrf&&!savedTask&&<button type="button" className="secondary" disabled={actionState==='pending'||actionState==='saved'}
          onClick={()=>void add(card)}>{actionState==='saved'?'اضافه شد':actionState==='pending'?'در حال افزودن…':'افزودن به چک‌لیست'}</button>}
        {actionState==='failed'&&<span role="alert">ذخیرهٔ اقدام انجام نشد. دوباره تلاش کنید.</span>}
        {onNavigate&&<button type="button" className="secondary" onClick={()=>onNavigate('actions')}>برنامه اقدام</button>}
      </section>;
    })}
  </div>;
}

export function CoachCards({cards,onNavigate}:{cards:readonly CoachCard[];onNavigate:(target:CoachCard['target'])=>void}){
  return <div className="coach-message-cards">{cards.map((card,index)=>
    <button type="button" className="secondary" key={index} onClick={()=>onNavigate(card.target)}>
      <BidiText text={card.title}/>
    </button>)}</div>;
}

async function coachApi<T>(path:string,method:'GET'|'POST'|'PUT'|'PATCH'='GET',
                           payload?:unknown,csrf?:string,signal?:AbortSignal):Promise<T>{
  const value=await api(path,method,payload,signal,csrf) as T;
  if(method!=='GET'&&(path==='profile'||path==='actions'||path.startsWith('actions/'))){
    window.dispatchEvent(new Event('coach-context-updated'));
  }
  return value;
}

type AmountField='monthly_income'|'monthly_expenses'|'monthly_installments'|'emergency_fund';
type Metrics={dti:number|null;savings_rate:number|null;emergency_coverage_months:number|null;status:string;score:number;gaps?:{emergency_fund_shortfall_toman?:number}};
type ProfileData={snapshot:{computed_metrics:Metrics}|null;
  amounts?:Record<`${AmountField}_toman`,string>;
  analytics?:{stages:{id:string;title:string}[];current_stage:string|null;monthly_surplus_toman:string|null}};

function Status({status}:{status:string}){
  return <span className="coach-status" data-status={status}>{status}</span>;
}

function ProfilePanel({csrf,hasAssessment}:{csrf:string;hasAssessment?:boolean}){
  const documents=useRef<HTMLDialogElement>(null);
  const [cashTarget,setCashTarget]=useState<HTMLSpanElement|null>(null);
  const [profile,setProfile]=useState<ProfileData>();
  const [hasAssets,setHasAssets]=useState(false);
  const [metrics,setMetrics]=useState<Metrics|null>(null);
  const [reviewRefresh,setReviewRefresh]=useState(0);
  const [loading,setLoading]=useState(true);
  const [loaded,setLoaded]=useState(false);
  const [error,setError]=useState('');
  const [toast,setToast]=useState('');
  useEffect(()=>{
    if(!toast)return;
    const timer=window.setTimeout(()=>setToast(''),4500);
    return ()=>window.clearTimeout(timer);
  },[toast]);
  function show(data:ProfileData){
    setProfile(data);
    setMetrics(data.snapshot?.computed_metrics??null);

  }
  useEffect(()=>{
    const controller=new AbortController();
    void coachApi<ProfileData>('profile','GET',undefined,undefined,controller.signal)
      .then(data=>{show(data);setLoaded(true);})
      .catch(error=>{if(!controller.signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  function refresh(){
    window.dispatchEvent(new Event('coach-context-updated'));
    setReviewRefresh(value=>value+1);
    void coachApi<ProfileData>('profile').then(show).catch(cause=>setError(requestError(cause)));
  }
  const stages=profile?.analytics?.stages??[];
  const cash=profile?.amounts&&profile.analytics?.monthly_surplus_toman!=null?[
    ['درآمد',profile.amounts.monthly_income_toman],['هزینه',profile.amounts.monthly_expenses_toman],
    ['اقساط',profile.amounts.monthly_installments_toman],['مازاد',profile.analytics.monthly_surplus_toman],
  ]:[];
  const scale=Math.max(1,...cash.map(([,value])=>Math.abs(Number(value))));
  const incomplete=!hasAssessment&&!hasAssets&&!Object.values(profile?.amounts??{}).some(value=>BigInt(value)!==0n);
  const displayMetrics=incomplete?null:metrics;

  return <>
    <div className="coach-controls dashboard-heading">
      <button type="button" className="secondary" onClick={()=>documents.current?.showModal()}>ورود از اکسل / سند</button>
    </div>
    <UnifiedModal ref={documents} title="ورود از اکسل / سند">
      <DocumentPanel csrf={csrf} onApplied={()=>{documents.current?.close();setToast('سند ثبت شد.');refresh();}}/>
    </UnifiedModal>
    {toast&&<p className="finance-toast" role="status">{toast}</p>}
    {loading&&<p role="status">در حال بارگیری وضعیت مالی…</p>}
    {error&&<p role="alert">{error}</p>}
    <div className="dashboard-grid dashboard-overview">
      <section className="dashboard-card">
        <h3>امتیاز سلامت مالی</h3>
        <svg className="health-gauge" role="img" aria-label={displayMetrics?'امتیاز '+number.format(displayMetrics.score):'امتیاز ثبت نشده'}
          viewBox="0 0 120 120">
          <circle cx="60" cy="60" r="48" stroke="#e2e8f0" strokeWidth="9" fill="none"/>
          {displayMetrics&&<circle cx="60" cy="60" r="48" fill="none" stroke={displayMetrics.status==='سبز'?'#059669':displayMetrics.status==='زرد'?'#d97706':'#dc2626'}
            strokeWidth="9" strokeLinecap="round" pathLength="100" strokeDasharray={displayMetrics.score+' 100'} transform="rotate(-90 60 60)"/>}
          <text x="60" y="60" dominantBaseline="middle" textAnchor="middle">{displayMetrics?number.format(displayMetrics.score):'—'}</text>
        </svg>
        <div className="gauge-caption">از <bdi dir="ltr">۱۰۰</bdi><Status status={displayMetrics?.status??'تکمیل‌نشده'}/></div>
      </section>
      <section className="dashboard-card">
        <LadderPreference csrf={csrf} enabled={loaded}/>
        <ol className="capability-stages">{stages.map(stage=><li key={stage.id}
          aria-current={stage.id===profile?.analytics?.current_stage?'step':undefined}>{stage.title}</li>)}</ol>
      </section>
      <section className="dashboard-card">
        <div className="financial-card-heading"><h3>جریان نقد ماهانه</h3><span ref={setCashTarget}/></div>
        {cash.length?<dl className="cash-flow">{cash.map(([label,value])=><div key={label}>
          <dt>{label}</dt><dd><BidiText text={tomanLabel(BigInt(value))}/></dd>
          <span className="cash-flow-track" aria-hidden="true"><span
            data-negative={Number(value)<0} style={{width:100*Math.abs(Number(value))/scale+'%'}}/>
          </span>
        </div>)}</dl>:<p>با ثبت درآمد و هزینه، نمودار نمایش داده می‌شود.</p>}
      </section>
    </div>
    {loaded&&<MemarProfile csrf={csrf} refresh={reviewRefresh} onSave={()=>{setToast('اعداد مالی ثبت شدند.');refresh();}} cashTarget={cashTarget} onBalanceData={setHasAssets}
      indicators={<>
        <div><dt>نسبت قسط به درآمد</dt><dd><bdi dir="ltr">{metrics?.dti==null?'—':percent(metrics.dti)}</bdi></dd></div>
        <div><dt>نرخ پس‌انداز</dt><dd><bdi dir="ltr">{metrics?.savings_rate==null?'—':percent(metrics.savings_rate)}</bdi></dd></div>
        <div><dt>پوشش صندوق اضطراری</dt><dd>{metrics?.emergency_coverage_months==null?'—':<><bdi dir="ltr">{number.format(metrics.emergency_coverage_months)}</bdi> ماه</>}</dd></div>
      </>}/>}
    {loaded&&<ProfileAnalysis csrf={csrf} profile={profile} metrics={displayMetrics}/>}
    {loaded&&<details className="dashboard-card financial-details"><summary>پرونده‌های بررسی متخصص</summary>
      <MyReviews key={reviewRefresh} csrf={csrf} sourceType="profile_risk" canRequest={false}/>
    </details>}
  </>;
}

type Question={id:string;text:string;group?:string;choices?:Record<string,string>};
type PackCard={pack_code:string;title:string;description:string;renderer_type:string;completion_status:'draft'|'submitted'|null;
  question_count:number;latest_result:Score|null;latest_submitted_at:string|null;latest_version_code?:string};
type Assessment={version_code:string;title:string;renderer_type:string;questions_json:Question[];submitted_result?:Score|null};
type Draft=Assessment&{revision:number;answers_json:Record<string,string>};
type Score={score?:number;status?:string;selected_title?:string;system_title?:string;stage_difference?:number;
  dimension_scores?:Record<string,number>;total?:number;allocation?:{equity:number;fixed_income:number}}&Partial<RadarResult>;

const dimensionLabels:Record<string,string>={budgeting:'بودجه‌بندی',debt:'مدیریت بدهی',
  emergency:'صندوق اضطراری',inflation:'تورم',goal_saving:'پس‌انداز هدفمند'};
const packTitles:Record<string,string>={memar_wheel_24:'خودآزمایی ۲۴سؤالی و چرخ زندگی مالی',
  memar_ladder_5:'خودارزیابی پلکان توانمندی مالی',memar_job_satisfaction_6:'ارزیابی رضایت شغلی',
  memar_risk_allocation:'آزمون ریسک‌پذیری و ترکیب سرمایه‌گذاری'};
const packTitle=(code:string,title:string)=>packTitles[code]??financialDisplayLabel(title);

const ladderCode='memar_ladder_5';
const jobCode='memar_job_satisfaction_6';
const isCatalogPack=(pack:PackCard)=>pack.pack_code!==ladderCode;
const submittedPack=(packs:PackCard[])=>packs.filter(pack=>pack.latest_result&&pack.latest_submitted_at)
  .sort((left,right)=>Date.parse(right.latest_submitted_at!)-Date.parse(left.latest_submitted_at!))[0];

type FinancialPriority={title:string;tab:'profile'|'assessment'};
const firstPriority:FinancialPriority={title:'شروع اولین آزمون',tab:'assessment'};
function currentPriority(profile:ProfileData|undefined,reserve:{emergency_target:string;is_emergency_complete:boolean}|undefined,packs:PackCard[]):FinancialPriority{
  const surplus=profile?.analytics?.monthly_surplus_toman;
  if(surplus!=null&&BigInt(surplus)<0n)return {title:'جبران کسری جریان نقد',tab:'profile'};
  const coverageGap=reserve?BigInt(reserve.emergency_target)>0n&&!reserve.is_emergency_complete:
    (profile?.snapshot?.computed_metrics.gaps?.emergency_fund_shortfall_toman??0)>0;
  if(coverageGap)return {title:'تکمیل صندوق اضطراری',tab:'profile'};
  const result=submittedPack(packs)?.latest_result;
  const weakest=result?weakestAxis(result):undefined;
  return weakest?{title:'تقویت '+weakest,tab:'assessment'}:firstPriority;
}

const jobQuestions:Record<string,string>={
  '1':'تا چه اندازه از ماهیت و جذابیت خودِ کارتان رضایت دارید؟',
  '2':'تا چه اندازه از برخورد، حمایت و شیوهٔ مدیریت سرپرست مستقیم خود رضایت دارید؟',
  '3':'تا چه اندازه از تناسب حقوق و مزایایتان با مسئولیت‌ها و عملکردتان رضایت دارید؟',
  '4':'تا چه اندازه از همکاری و رابطهٔ حرفه‌ای با همکاران خود رضایت دارید؟',
  '5':'تا چه اندازه از فرصت‌های یادگیری، پیشرفت و ارتقای شغلی خود رضایت دارید؟',
  '6':'تا چه اندازه از شرایط و امنیت شغلی برای ادامهٔ همکاری در این سازمان رضایت دارید؟',
};

function weakestAxis(score:Score){
  if(score.weakest?.length)return score.weakest[0];
  const dimensions=Object.entries(score.dimension_scores??{}).sort((a,b)=>a[1]-b[1]);
  return dimensions[0]?dimensionLabels[dimensions[0][0]]??dimensions[0][0]:undefined;
}

function LadderPreference({csrf,enabled}:{csrf:string;enabled:boolean}){
  const dialog=useRef<HTMLDialogElement>(null);
  const formId=useId();
  const [detail,setDetail]=useState<{assessment:Assessment;draft:Draft|null;attempt:{computed_result_json:Score;answers_json:Record<string,string>;version_code:string}|null}>();
  const [selected,setSelected]=useState('');
  const [saved,setSaved]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    void coachApi<NonNullable<typeof detail>>('assessments/packs/'+ladderCode,'GET',undefined,undefined,controller.signal)
      .then(data=>{
        setDetail(data);
        const id=(data.draft??data.assessment).questions_json[0]?.id;
        setSaved(id?(data.draft??data.attempt)?.answers_json[id]??'':'');
      }).catch(cause=>{if(!controller.signal.aborted)setError(requestError(cause));});
    return ()=>controller.abort();
  },[]);
  const definition=detail?.draft??detail?.assessment;
  const question=definition?.questions_json[0];
  const choices=question?.choices??{};
  const locked=Boolean(detail?.attempt&&detail.attempt.version_code===detail.assessment.version_code);
  async function save(event:FormEvent){
    event.preventDefault();
    if(!definition||!question||!selected||busy||locked)return;
    setBusy(true);setError('');
    try{
      const {draft}=await coachApi<{draft:Draft}>('assessments/draft?pack_code='+ladderCode,'PUT',{
        version_code:definition.version_code,revision:detail?.draft?.revision??0,answers:{[question.id]:selected},
      },csrf);
      setDetail(previous=>previous?{...previous,draft:{...definition,...draft}}:previous);
      setSaved(selected);
      dialog.current?.close();
    }catch(cause){setError(requestError(cause));}
    finally{setBusy(false);}
  }
  return <>
    <div className="financial-card-heading"><h3>پلکان توانمندی مالی</h3>
      <EditSection label="پلکان توانمندی مالی" text="تنظیم پلهٔ من" disabled={!enabled}
        onClick={()=>{setSelected(saved);dialog.current?.showModal();}}/>
    </div>
    {saved&&choices[saved]&&<p className="ladder-selected">پلهٔ انتخابی شما · {choices[saved]}</p>}
    <UnifiedModal ref={dialog} title="تنظیم پلهٔ من">
      {error&&<p role="alert">{error}</p>}
      {question&&<form id={formId} onSubmit={save} className="coach-form">
        <p>پله‌ای را انتخاب کنید که به برداشت شما از وضعیت فعلی‌تان نزدیک‌تر است.</p>
        {Object.entries(choices).map(([id,label])=><label className="coach-choice" key={id}>
          <input type="radio" name="perceived-stage" checked={selected===id} disabled={busy||locked}
            onChange={()=>setSelected(id)}/>{label}
        </label>)}
        {locked?<p>پلهٔ انتخابی از نتیجهٔ ثبت‌شدهٔ همین نسخه خوانده می‌شود.</p>:
          <ModalActions><button type="submit" form={formId} disabled={!selected||busy}>ثبت پلهٔ من</button></ModalActions>}
      </form>}
    </UnifiedModal>
  </>;
}

function ScoreBar({value,max=100,label}:{value:number;max?:number;label:string}){
  return <div className="score-bar" role="progressbar" aria-label={label} aria-valuenow={value} aria-valuemin={0} aria-valuemax={max}>
    <span data-level={value/max<.6?'practice':'steady'} style={{width:100*value/max+'%'}}/>
  </div>;
}

const domainAdvice:Record<string,{strength:string;practice:string}>={
  'بودجه‌بندی':{strength:'ثبت و مرور هزینه‌های ماهانه را ادامه دهید.',practice:'برای یک هفته هر هزینه را یادداشت و هزینه‌های ضروری و قابل‌کاهش را جدا کنید.'},
  'مدیریت بدهی':{strength:'فهرست اقساط و زمان پرداخت را در دسترس نگه دارید.',practice:'فهرست بدهی‌ها را بر اساس سررسید و هزینهٔ مالی مرتب کنید.'},
  'صندوق اضطراری':{strength:'موجودی صندوق و پوشش ماهانه را پس از هر برداشت مرور کنید.',practice:'در داشبورد هدف صندوق را مشخص کنید و یک واریز متناسب با مازاد ماه تعریف کنید.'},
  'تورم':{strength:'قدرت خرید را هنگام تنظیم هدف‌ها در نظر بگیرید.',practice:'برآورد هزینهٔ یکی از هدف‌ها را با قیمت فعلی مقایسه و زمان یا مبلغ هدف را تنظیم کنید.'},
  'پس‌انداز هدفمند':{strength:'برای هدف‌های مشخص، مبلغ و زمان‌بندی را حفظ کنید.',practice:'یک هدف، مهلت و مبلغ قابل کنار گذاشتن در هر ماه تعیین کنید.'},
  'خرج و پس‌انداز':{strength:'عادت‌های ثبت خرج و کنار گذاشتن پول را حفظ کنید.',practice:'برای یک هفته مخارج را ثبت کنید و یک هزینهٔ قابل‌کاهش مشخص کنید.'},
  'اعتبار و بدهی':{strength:'مرور سررسید و هزینهٔ بدهی‌ها را ادامه دهید.',practice:'مانده، قسط و سررسید هر بدهی را بنویسید و برای قسط بعدی یادآور بگذارید.'},
  'کاریابی و درآمد':{strength:'پیگیری فرصت‌های رشد شغلی را در برنامه نگه دارید.',practice:'یک مهارت قابل فروش انتخاب کنید و این هفته یک فرصت شغلی مرتبط را بررسی کنید.'},
  'سرمایه‌گذاری':{strength:'هدف‌ها و افق زمانی سرمایه‌گذاری‌تان را دوره‌ای مرور کنید.',practice:'برای هر هدف، افق زمانی و میزان زیان قابل‌تحمل را یادداشت کنید.'},
  'مدیریت ریسک و بیمه':{strength:'فهرست پوشش‌ها و تاریخ تمدید بیمه‌ها را به‌روز نگه دارید.',practice:'پوشش، سقف و استثناهای بیمهٔ اصلی را با بزرگ‌ترین ریسک زندگی‌تان مقایسه کنید.'},
  'خودِ کار':{strength:'ویژگی‌های رضایت‌بخش کارتان را شناسایی و حفظ کنید.',practice:'یک وظیفهٔ کم‌جذاب را مشخص کنید و دربارهٔ تغییر روش انجام آن گفت‌وگو کنید.'},
  'مافوق':{strength:'گفت‌وگوهای منظم با سرپرست را ادامه دهید.',practice:'برای جلسهٔ بعد با سرپرست یک درخواست مشخص و یک مثال آماده کنید.'},
  'حقوق':{strength:'تعادل میان دریافتی و نقش خود را دوره‌ای مرور کنید.',practice:'مسئولیت‌ها، دستاوردها و داده‌های معتبر حقوق برای نقش مشابه را پیش از مذاکره جمع‌آوری کنید.'},
  'همکاران':{strength:'رفتارهایی را که همکاری را آسان کرده‌اند تکرار کنید.',practice:'یک مشکل مشخص همکاری را با یک گفت‌وگوی کوتاه و یک توافق قابل‌سنجش پیگیری کنید.'},
  'رشد':{strength:'زمان یادگیری و بازخورد را در تقویم کاری نگه دارید.',practice:'یک مهارت را برای چهار هفتهٔ آینده انتخاب و با سرپرست دربارهٔ تمرین آن توافق کنید.'},
  'نگهداشت':{strength:'شرایطی را که ماندن در شغل را ارزشمند می‌کند ثبت کنید.',practice:'مهم‌ترین شرط ادامهٔ همکاری را مشخص کنید و دربارهٔ آن زمان گفت‌وگو بگیرید.'},
  'تصمیمات مالی':{strength:'مقایسهٔ گزینه‌ها پیش از تعهد مالی را ادامه دهید.',practice:'پیش از خرید بعدی، هزینهٔ کامل و یک جایگزین را در فیلتر خرید ثبت کنید.'},
};

function WheelReport({result}:{result:RadarResult}){
  const max=result.max;
  const total=Math.round(100*result.axes.reduce((sum,axis)=>sum+axis.score,0)/(max*result.axes.length));
  const ranked=[...result.domains].sort((a,b)=>a.score-b.score);
  const strengths=ranked.filter(axis=>axis.score/max>=.7).reverse().slice(0,2);
  const priorities=ranked.filter(axis=>axis.score<max).slice(0,2);
  return <>
    <dl className="wheel-domains" aria-label={result.domains.length===6?'امتیاز شش محور':'امتیاز محورها'}>
      {result.domains.map(axis=><div key={axis.label} className="dashboard-card">
        <dt>{axis.label}</dt>
        <dd><bdi dir="ltr">{number.format(100*axis.score/max)}٪</bdi></dd>
        <ScoreBar value={100*axis.score/max} label={'امتیاز '+axis.label}/>
      </div>)}
    </dl>
    <section className="wheel-report" aria-label="گزارش تحلیلی و برنامهٔ پیشنهادی">
      <h3>گزارش تحلیلی و برنامهٔ پیشنهادی</h3>
      <p>امتیاز کل خودارزیابی <bdi dir="ltr">{number.format(total)}٪</bdi> است.
        {priorities.length>0?' تمرین را از محورهای با امتیاز پایین‌تر شروع کنید.':' پاسخ‌ها در همهٔ محورها در سطح بالای مقیاس قرار دارند.'}</p>
      <h4>نقاط قوت</h4>
      {strengths.length>0?<ul>{strengths.map(axis=><li key={axis.label}><strong>{axis.label}</strong> · {domainAdvice[axis.label]?.strength??'عادت‌های مؤثر این حوزه را یادداشت و ادامه دهید.'}</li>)}</ul>:
        <p>در این پاسخ‌ها محوری به ۷۰٪ نرسیده است. یک عادت کوچک و پایدار برای شروع انتخاب کنید.</p>}
      <h4>موارد نیازمند اصلاح</h4>
      {priorities.length>0?<ul>{priorities.map(axis=><li key={axis.label}><strong>{axis.label}</strong> · {domainAdvice[axis.label]?.practice??'یکی از پاسخ‌های با نمرهٔ پایین را به یک تمرین هفتگی تبدیل کنید.'}</li>)}</ul>:
        <p>پاسخ‌ها را پس از یک تغییر مهم در درآمد، هزینه یا تعهدات مالی دوباره مرور کنید.</p>}
      <h4>گام‌های پیشنهادی</h4>
      <ol>
        <li>{priorities[0]?'تمرین «'+priorities[0].label+'» را به یک اقدام در برنامهٔ این هفته تبدیل کنید.':'یک عادت موفق را برای این هفته در برنامهٔ اقدام ثبت کنید.'}</li>
        <li>برای بررسی پیشرفت، یک روز و یک معیار ساده تعیین کنید.</li>
        <li>پایان هفته نتیجه را مرور و اقدام بعدی را انتخاب کنید.</li>
      </ol>
    </section>
  </>;
}

function PackResult({score,title,compact=false,onReport,job=false,fullReport=false}:{score:Score;title:string;compact?:boolean;onReport?:()=>void;job?:boolean;fullReport?:boolean}){
  const dimensions=Object.entries(score.dimension_scores??{}).map(([id,value])=>
    ({id,label:dimensionLabels[id]??id,score:value}));
  const radar=score.axes?score as RadarResult:dimensions.length>=3?{
    axes:dimensions,max:100,domains:dimensions,
    strongest:dimensions.filter(axis=>axis.score===Math.max(...dimensions.map(item=>item.score))).map(axis=>axis.label),
    weakest:dimensions.filter(axis=>axis.score===Math.min(...dimensions.map(item=>item.score))).map(axis=>axis.label),
  }:null;
  const wheel=radar?.domains.length===6&&(radar.axes.length===24||job)?radar:null;
  const chart=wheel?{...wheel,axes:wheel.domains.map(axis=>({...axis,id:axis.label}))}:radar;
  const summary=<>
    {score.score!==undefined&&<span><bdi dir="ltr">{number.format(score.score)}</bdi> از <bdi dir="ltr">۱۰۰</bdi></span>}
    {score.status&&<Status status={score.status}/>}
    {score.selected_title&&<p>پلهٔ انتخابی · {score.selected_title}</p>}
    {score.system_title&&<p>پلهٔ محاسبه‌شده · {score.system_title}
      {score.stage_difference===0?' (یکسان با انتخاب شما)':null}
      {score.stage_difference!==undefined&&score.stage_difference!==null&&score.stage_difference!==0&&
        <> (انتخاب شما {number.format(Math.abs(score.stage_difference))} پله
          {score.stage_difference>0?' بالاتر':' پایین‌تر'} است)</>}
    </p>}
    {score.allocation&&<p>امتیاز <bdi dir="ltr">{number.format(score.total??0)}</bdi> ·
      سهامی <bdi dir="ltr">{number.format(score.allocation.equity)}٪</bdi> ·
      درآمد ثابت <bdi dir="ltr">{number.format(score.allocation.fixed_income)}٪</bdi></p>}
  </>;
  if(compact)return <>
    {chart&&<RadarWheelChart compact title={title} result={chart} showPercent={Boolean(wheel)}/>}
    <div className="assessment-summary">
      <h3>آخرین ارزیابی</h3>
      <h4>{title}</h4>
      {summary}
      {weakestAxis(score)&&<p>اولویت بررسی · {weakestAxis(score)}</p>}
      {onReport&&<button type="button" className="secondary" onClick={onReport}>مشاهدهٔ تحلیل کامل</button>}
    </div>
  </>;
  const report=wheel??(fullReport?radar:null);
  return <>{chart&&<RadarWheelChart title={title} result={chart} showPercent={Boolean(report)}/>}{summary}
    {report?<WheelReport result={report}/>:fullReport&&<div className="analysis-report">
      <h3>گام عملی</h3>
      <p>پاسخ‌های دشوار این ارزیابی را مرور و یکی را به تمرینی قابل‌پیگیری برای هفتهٔ آینده تبدیل کنید.</p>
    </div>}
  </>;
}

function ProfileAnalysis({csrf,profile,metrics}:{csrf:string;profile?:ProfileData;metrics:Metrics|null}){
  const dialog=useRef<HTMLDialogElement>(null);
  const surplus=metrics?profile?.analytics?.monthly_surplus_toman:null;
  const flow=surplus==null?null:BigInt(surplus);
  const coverage=metrics?.emergency_coverage_months;
  const savings=metrics?.savings_rate;
  const cashLine=flow==null?'برای تحلیل جریان نقد، ابتدا درآمد، هزینه و اقساط را ثبت کنید.':
    flow===0n?'درآمد و مجموع خروجی‌های ماهانه برابرند.':
    (flow<0n?'کسری ماهانه':'مازاد ماهانه')+' شما '+tomanLabel(flow<0n?-flow:flow)+' است.';
  const reserveLine=coverage==null?'پوشش صندوق با ثبت هزینه‌های ضروری و موجودی مشخص می‌شود.':
    'صندوق اضطراری معادل '+number.format(coverage)+' ماه از خروجی‌های شما را پوشش می‌دهد.';
  return <section className="finance-analysis" aria-label="خلاصهٔ تحلیل وضعیت مالی">
    <h3>خلاصهٔ تحلیل وضعیت مالی</h3>
    <p><BidiText text={cashLine}/></p>
    <p><BidiText text={reserveLine}/></p>
    <button type="button" className="secondary" onClick={()=>dialog.current?.showModal()}>مشاهدهٔ تحلیل کامل</button>
    <UnifiedModal ref={dialog} title="تحلیل کامل وضعیت مالی">
      <div className="analysis-report">
        <h3>وضعیت فعلی</h3>
        <p><BidiText text={cashLine}/></p>
        <p><BidiText text={reserveLine}/></p>
        {metrics&&<p>سلامت مالی <Status status={metrics.status}/> · <bdi dir="ltr">{number.format(metrics.score)}</bdi> از ۱۰۰</p>}
        <h3>نقاط قوت</h3>
        <p>{flow!==null&&flow>0n?'مازاد ماهانه برای پس‌انداز یا کاهش بدهی در اختیار دارید.':
          coverage&&coverage>0?'موجودی صندوق بخشی از هزینه‌های پیش‌بینی‌نشده را پوشش می‌دهد.':
          'با ثبت و مرور منظم اعداد می‌توانید نقاط قوت را مشخص کنید.'}</p>
        <h3>ریسک‌ها</h3>
        <p>{flow!==null&&flow<0n?'کسری تکرارشونده ممکن است پس‌انداز را کم کند یا شما را به بدهی تازه وابسته کند.':
          savings==null?'تا ثبت درآمد و هزینه، نرخ پس‌انداز مشخص نیست.':
          <>نرخ پس‌انداز فعلی <bdi dir="ltr">{percent(savings)}</bdi> است. برای تعهد مالی تازه ظرفیت ماهانه را بررسی کنید.</>}</p>
        <h3>گام‌های عملی</h3>
        <ol>
          <li>{flow==null?'اعداد جریان نقد را کامل کنید.':flow<0n?'یک هزینهٔ قابل‌کاهش انتخاب و کاهش واقعی آن را تا پایان ماه ثبت کنید.':
            'بخشی از مازاد را با انتقال منظم به صندوق اضطراری اختصاص دهید.'}</li>
          <li>موجودی صندوق‌ها و سررسید قسط بعدی را مرور کنید.</li>
          <li>هفتهٔ بعد جریان نقد را دوباره بررسی و یک اقدام تازه انتخاب کنید.</li>
        </ol>
        {metrics&&<MyReviews csrf={csrf} sourceType="profile_risk" requestLabel="ارسال گزارش برای مشاور" compact/>}
      </div>
    </UnifiedModal>
  </section>;
}

export type AssessmentExitGuard={current:((leave:()=>void)=>void)|null};

function AssessmentPanel({csrf,exitGuard}:{csrf:string;exitGuard?:AssessmentExitGuard}){
  const [packs,setPacks]=useState<PackCard[]>([]);
  const report=useRef<HTMLDialogElement>(null);
  const pageStart=useRef<HTMLElement|null>(null);
  const [selection,setSelection]=useState('');
  const localGuard=useRef<AssessmentExitGuard['current']>(null);
  const guard=exitGuard??localGuard;
  const [error,setError]=useState('');
  const [loading,setLoading]=useState(true);
  useEffect(()=>{
    const controller=new AbortController();
    void coachApi<{items:PackCard[]}>('assessments/packs','GET',undefined,undefined,controller.signal)
      .then(({items})=>setPacks(items.filter(isCatalogPack)))
      .catch(error=>{if(!controller.signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  const latest=submittedPack(packs);
  useLayoutEffect(()=>{
    const panel=pageStart.current?.closest('.coach-panel');
    if(panel)panel.scrollTop=0;
  },[selection]);
  const selected=packs.find(pack=>pack.pack_code===selection);
  if(selected)return <section className="assessment-wizard" ref={pageStart}>
    <button type="button" className="secondary" onClick={()=>{const leave=()=>setSelection('');if(guard.current)guard.current(leave);else leave();}}>بازگشت به آزمون‌ها</button>
    <PackAttempt key={selection} csrf={csrf} pack={selection} exitGuard={guard} onLeave={()=>setSelection('')}
      onStatus={(status,score,submittedAt,version)=>setPacks(current=>current.map(item=>item.pack_code===selection?
        {...item,completion_status:status??(item.latest_result?'submitted':null),...(score&&submittedAt?{latest_result:score,latest_submitted_at:submittedAt,latest_version_code:version}:{})}:item))}/>
  </section>;
  return <>
    <span ref={pageStart} aria-hidden="true"/>
    <SectionGuideCard section="assessment"/>
    {loading&&<p role="status">در حال بارگیری بسته‌ها…</p>}
    {error&&<p role="alert">{error}</p>}
    {!loading&&<section className="assessment-overview" aria-label="آخرین ارزیابی">
      {latest?.latest_result?<PackResult compact score={latest.latest_result} title={packTitle(latest.pack_code,latest.title)}
        job={latest.pack_code===jobCode} onReport={()=>report.current?.showModal()}/>
        :<div className="assessment-summary"><h3>آخرین ارزیابی</h3><p>هنوز ارزیابی ثبت نشده است.</p></div>}
    </section>}
    {latest?.latest_result&&<UnifiedModal ref={report} title="تحلیل کامل آخرین ارزیابی">
      <PackResult score={latest.latest_result} title={packTitle(latest.pack_code,latest.title)}
        job={latest.pack_code===jobCode} fullReport/>
    </UnifiedModal>}
    {!loading&&!error&&!packs.length&&<p>آزمون فعالی در دسترس نیست.</p>}
    <div className="dashboard-grid assessment-catalog" aria-label="بسته‌های آزمون">
      {packs.map(pack=><article className="dashboard-card" key={pack.pack_code}>
        <h3>{packTitle(pack.pack_code,pack.title)}</h3>
        <p>{financialDisplayLabel(pack.description)||'ارزیابی توانمندی و اولویت‌های مالی'}</p>
        <p><bdi dir="ltr">{number.format(pack.question_count)}</bdi> سؤال · {pack.completion_status==='submitted'?'تکمیل شده':
          pack.completion_status==='draft'?'در حال تکمیل':'شروع نشده'}</p>
        <button type="button" className="secondary" onClick={()=>setSelection(pack.pack_code)}>
          {pack.completion_status==='submitted'?'مشاهدهٔ نتیجه':pack.completion_status==='draft'?'ادامهٔ آزمون':'شروع آزمون'}
        </button>
      </article>)}
    </div>
  </>;
}

function validDraftAnswers(assessment:Assessment,values:Record<string,string>){
  const valid:Record<string,string>={};
  for(const question of assessment.questions_json){
    const value=values[question.id];
    const allowed=assessment.renderer_type==='radar_6'?/^(?:[0-9]|[1-9][0-9]|100)$/.test(value??''):
      typeof value==='string'&&Object.hasOwn(question.choices??{},value);
    if(allowed)valid[question.id]=value;
  }
  if(assessment.renderer_type==='ladder_5'&&typeof values._note==='string'&&values._note.length<=500&&!values._note.includes('\0')){
    valid._note=values._note;
  }
  return valid;
}

function SatisfactionScore({value,disabled,onPick}:{value:string;disabled:boolean;onPick:(value:string)=>void}){
  const id=useId();
  const [editing,setEditing]=useState(false);
  const [typed,setTyped]=useState('');
  return <div className="satisfaction-score">
    <label htmlFor={id}>میزان رضایت از ۰ تا ۱۰۰</label>
    <div className="satisfaction-controls">
      <input id={id} dir="ltr" inputMode="numeric" disabled={disabled} value={editing?typed:value}
        onFocus={()=>{setEditing(true);setTyped(value);}}
        onBlur={()=>setEditing(false)} onChange={event=>{
          const next=event.target.value.replace(/[۰-۹٠-٩]/gu,c=>String(c.charCodeAt(0)%16));
          if(!/^[0-9]{0,3}$/.test(next)||Number(next)>100)return;
          setTyped(next);
          if(next!=='')onPick(String(Number(next)));
        }}/>
      <div className="quick-values" role="group" aria-label="انتخاب سریع امتیاز رضایت">
        {[0,20,40,60,80,100].map(score=><button type="button" className="coach-chip" key={score}
          disabled={disabled} aria-pressed={value===String(score)} onClick={()=>{setEditing(false);onPick(String(score));}}>
          {number.format(score)}
        </button>)}
      </div>
    </div>
    <small>۰ یعنی کاملاً ناراضی و ۱۰۰ یعنی کاملاً راضی.</small>
  </div>;
}

function PackAttempt({csrf,pack,onStatus,exitGuard,onLeave}:{
  csrf:string;pack:string;onStatus:(status:'draft'|'submitted'|null,score?:Score,submittedAt?:string,version?:string)=>void;
  exitGuard:AssessmentExitGuard;onLeave:()=>void;
}){
  const query='?pack_code='+pack;
  const formElement=useRef<HTMLFormElement>(null);
  const [step,setStep]=useState(0);
  const [previous,setPrevious]=useState<Score|null>(null);
  const [assessment,setAssessment]=useState<Assessment|null>(null);
  const [answers,setAnswers]=useState<Record<string,string>>({});
  const [score,setScore]=useState<Score|null>(null);
  const [loading,setLoading]=useState(true);
  const [pending,setPending]=useState(0);
  const [leaving,setLeaving]=useState(false);
  const exitDialog=useRef<HTMLDialogElement>(null);
  const leaveTarget=useRef<(()=>void)|null>(null);
  const original=useRef<Record<string,string>>({});
  const persisted=useRef<Record<string,string>>({});
  const [submitting,setSubmitting]=useState(false);
  const [error,setError]=useState('');
  const revision=useRef(0);
  const latestAnswers=useRef<Record<string,string>>({});
  const queue=useRef(Promise.resolve());

  useEffect(()=>{
    const controller=new AbortController();
    const signal=controller.signal;
    void coachApi<{assessment:Assessment;draft:Draft|null;attempt:{computed_result_json:Score}|null}>(
      'assessments/packs/'+pack,'GET',undefined,undefined,signal
    ).then(({assessment:active,draft,attempt})=>{
      const currentDraft=draft?.questions_json?draft:null;
      setAssessment(currentDraft??active);
      if(currentDraft){
        latestAnswers.current=validDraftAnswers(currentDraft,currentDraft.answers_json);setAnswers(latestAnswers.current);
        original.current=persisted.current=latestAnswers.current;
        revision.current=currentDraft.revision;
        const firstMissing=currentDraft.questions_json.findIndex(question=>!currentDraft.answers_json[question.id]);
        setStep(firstMissing<0?currentDraft.questions_json.length-1:firstMissing);
      }else if(active.submitted_result&&attempt)setScore(active.submitted_result);
      else if(attempt)setPrevious(attempt.computed_result_json);
    }).catch(error=>{if(!signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[pack]);
  function saveAnswer(id:string,answer:string){
    if(!assessment)return;
    const updated=validDraftAnswers(assessment,{...latestAnswers.current,[id]:answer});
    latestAnswers.current=updated;
    setAnswers(updated);
    persist(updated);
  }

  async function write(values:Record<string,string>){
    if(!assessment||JSON.stringify(persisted.current)===JSON.stringify(values))return;
    const {draft}=await coachApi<{draft:Draft}>('assessments/draft'+query,'PUT',{
      version_code:assessment.version_code,revision:revision.current,answers:values,
    },csrf);
    revision.current=draft.revision;
    persisted.current=values;
    onStatus(Object.values(values).some(Boolean)?'draft':null);
  }

  function persist(values:Record<string,string>){
    setError('');setPending(value=>value+1);
    queue.current=queue.current.then(async ()=>{
      try{await write(values);}
      catch(error){if(latestAnswers.current===values)setError(requestError(error));}
      finally{setPending(value=>value-1);}
    });
  }

  useLayoutEffect(()=>{
    if(!assessment||score)return;
    const requestExit=(leave:()=>void)=>{
      if(submitting)return;
      leaveTarget.current=leave;
      if(!exitDialog.current?.open)exitDialog.current?.showModal();
    };
    exitGuard.current=requestExit;
    return ()=>{if(exitGuard.current===requestExit)exitGuard.current=null;};
  },[assessment,score,exitGuard,submitting]);

  async function leave(save:boolean){
    if(leaving)return;
    setLeaving(true);setError('');
    try{
      await queue.current;
      await write(save?latestAnswers.current:original.current);
      exitDialog.current?.close();
      onLeave();
      leaveTarget.current?.();
    }catch(error){setError(requestError(error));}
    finally{setLeaving(false);}
  }

  async function submit(event:FormEvent){
    event.preventDefault();
    if(!assessment||submitting)return;
    const missing=assessment.questions_json.findIndex(question=>!latestAnswers.current[question.id]);
    if(missing>=0){
      setStep(missing);
      setError('سؤال '+number.format(missing+1)+' هنوز بی‌پاسخ است. برای ثبت نهایی همهٔ سؤال‌ها را پاسخ دهید.');
      return;
    }
    setSubmitting(true);setError('');
    try{
      await queue.current;
      await write(latestAnswers.current);
      const data=await coachApi<{attempt:{computed_result_json:Score;submitted_at:string}}>('assessments/submit'+query,'POST',{
        version_code:assessment.version_code,revision:revision.current,
      },csrf);
      setScore(data.attempt.computed_result_json);
      window.dispatchEvent(new Event('coach-context-updated'));
      onStatus('submitted',data.attempt.computed_result_json,data.attempt.submitted_at,assessment.version_code);
    }catch(error){setError(requestError(error));}
    finally{setSubmitting(false);}
  }
  useLayoutEffect(()=>{
    const panel=formElement.current?.closest('.coach-panel');
    if(panel)panel.scrollTop=0;
  },[step]);
  const last=assessment?step===assessment.questions_json.length-1:false;
  const answered=assessment?.questions_json.filter(question=>answers[question.id]!==undefined).length??0;
  return <>
    <UnifiedModal ref={exitDialog} title="خروج از آزمون">
      <p>می‌توانید پاسخ‌های این نوبت را نگه دارید یا با پاسخ‌های قبلی ادامه دهید.</p>
      {error&&<p role="alert">{error}</p>}
      <ModalActions>
        <button type="button" className="secondary" disabled={leaving} onClick={()=>exitDialog.current?.close()}>ادامهٔ آزمون</button>
        <button type="button" className="primary" disabled={leaving} onClick={()=>void leave(true)}>ذخیره و خروج</button>
        <button type="button" className="secondary" disabled={leaving} onClick={()=>void leave(false)}>خروج بدون ذخیره</button>
      </ModalActions>
    </UnifiedModal>
    {loading&&<p role="status">در حال بارگیری آزمون…</p>}
    {error&&<p role="alert">{error}</p>}
    {score?<section className="assessment-result">
      <h3>نتیجهٔ ثبت‌شده</h3>
      <PackResult score={score} title={packTitle(pack,assessment?.title??'نتیجهٔ آزمون')} job={pack===jobCode}/>
    </section>:assessment?<form ref={formElement} className="coach-form" onSubmit={submit}>
      <h3>{packTitle(pack,assessment.title)}</h3>
      <div className="wizard-progress">سؤال {number.format(step+1)} از {number.format(assessment.questions_json.length)}
        <ScoreBar value={answered} max={assessment.questions_json.length} label="پیشرفت پاسخ‌دهی"/>
      </div>
      {previous&&<details><summary>نتیجهٔ نسخهٔ پیشین</summary>
        <PackResult score={previous} title={packTitle(pack,assessment.title)}/></details>}
      {assessment.questions_json.slice(step,step+1).map(question=><section className="wizard-question" key={question.id}
        role="group" aria-labelledby={'question-'+question.id}>
        {question.group&&<span className="wizard-category">{financialDisplayLabel(question.group)}</span>}
        <h4 id={'question-'+question.id}><BidiText text={financialDisplayLabel(assessment.version_code==='memar_job_satisfaction_6-v1'?jobQuestions[question.id]??question.text:question.text)}/></h4>
        {assessment.renderer_type==='radar_6'&&<SatisfactionScore
          value={answers[question.id]??''} disabled={submitting} onPick={value=>saveAnswer(question.id,value)}/>}
        {Object.entries(question.choices??{}).map(([id,label])=><label className="coach-choice" key={id}>
          <input type="radio" name={question.id} value={id} disabled={submitting} checked={answers[question.id]===id}
            onChange={()=>saveAnswer(question.id,id)}/><BidiText text={label}/>
        </label>)}
      </section>)}
      {last&&assessment.renderer_type==='ladder_5'&&<label>یادداشت کوتاه
        <textarea maxLength={500} disabled={submitting} value={answers._note??''}
          onChange={event=>setAnswers(current=>({...current,_note:event.target.value}))}
          onBlur={event=>{if((latestAnswers.current._note??'')!==event.target.value)saveAnswer('_note',event.target.value);}}/>
      </label>}
      <div className="coach-form-footer">
        <button type="button" className="secondary" disabled={step===0||submitting}
          onClick={()=>{setError('');setStep(value=>value-1);}}>قبلی</button>
        {last?<button type="submit" disabled={submitting}>{submitting?'در حال ثبت…':'ثبت نهایی آزمون'}</button>:
          <button type="button" onClick={()=>{setError('');setStep(value=>value+1);}}>بعدی</button>}
        {error&&!pending&&latestAnswers.current!==persisted.current&&<button type="button" className="secondary"
          onClick={()=>persist(latestAnswers.current)}>تلاش دوباره برای ذخیره</button>}
      </div>
    </form>:!loading&&!error&&<p>آزمون فعالی در دسترس نیست.</p>}
  </>;
}

type ActionTask={id:string;title:string;category:string;priority:string;is_completed:boolean};
const categories:Record<string,string>={budget:'بودجه',debt:'بدهی',savings:'پس‌انداز',emergency:'صندوق اضطراری',planning:'برنامه‌ریزی'};
const priorities:Record<string,string>={high:'اولویت بالا',medium:'اولویت متوسط',low:'اولویت کم'};

const actionEffects:Record<string,string>={
  budget:'با مشخص شدن خروجی‌های ماهانه، می‌توانید کسری و هزینهٔ قابل‌کاهش را زودتر پیدا کنید.',
  debt:'مرور مانده و سررسیدها احتمال قسط عقب‌افتاده را کم می‌کند و فضای بودجه را روشن‌تر می‌کند.',
  savings:'مبلغی کوچک و منظم برای هدف مالی از هزینه‌های روزمره جدا می‌شود.',
  emergency:'ذخیرهٔ در دسترس بزرگ‌تر می‌شود و برای خرج ناگهانی کمتر به بدهی نیاز پیدا می‌کنید.',
  planning:'با تعیین زمان و بررسی نتیجه، می‌توانید ببینید این کار چه تغییری در برنامهٔ مالی ایجاد کرده است.',
};

function ActionsPanel({csrf}:{csrf:string}){
  const [tasks,setTasks]=useState<ActionTask[]>([]);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState<string|null>(null);
  const [error,setError]=useState('');
  const [title,setTitle]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    void coachApi<{items:ActionTask[]}>('actions','GET',undefined,undefined,controller.signal)
      .then(data=>setTasks(data.items))
      .catch(error=>{if(!controller.signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  async function add(generate:boolean){
    if(busy)return;
    setBusy('create');setError('');
    try{
      const {items}=await coachApi<{items:ActionTask[]}>('actions','POST',generate?{generate:true}:
        {title:title.trim(),category:'planning',priority:'medium',source:'manual'},csrf);
      if(generate)setTasks(items);
      else{setTasks(old=>[...items,...old]);setTitle('');}
      window.dispatchEvent(new Event('coach-context-updated'));
    }catch(error){setError(requestError(error));}
    finally{setBusy(null);}
  }
  async function toggle(task:ActionTask){
    if(busy)return;
    setBusy(task.id);setError('');
    try{
      const {item}=await coachApi<{item:ActionTask}>('actions/'+task.id,'PATCH',{is_completed:!task.is_completed},csrf);
      setTasks(old=>old.map(value=>value.id===item.id?item:value));
      window.dispatchEvent(new Event('coach-context-updated'));
    }catch(error){setError(requestError(error));}
    finally{setBusy(null);}
  }
  const completed=tasks.filter(task=>task.is_completed).length;
  const upcoming=tasks.find(task=>!task.is_completed);
  return <>
    <section className="actions-card">
      <div className="actions-heading">
        <h3>اقدام‌ها</h3>
        <button type="button" className="secondary" disabled={Boolean(busy)||loading} onClick={()=>void add(true)}>ساخت برنامهٔ پیشنهادی</button>
      </div>
      {!loading&&<div className="action-progress" aria-label="پیشرفت و اثر برنامه">
        <p role="status"><strong>{number.format(completed)} از {number.format(tasks.length)} اقدام انجام شد</strong></p>
        <ScoreBar value={completed} max={Math.max(1,tasks.length)} label="پیشرفت برنامهٔ اقدام"/>
        <p>{upcoming?actionEffects[upcoming.category]??actionEffects.planning:
          completed?'همهٔ اقدام‌ها انجام شده‌اند. نتیجهٔ آن‌ها را در داشبورد و برنامهٔ هفته مرور کنید.':
          'یک اقدام اضافه کنید یا برنامهٔ پیشنهادی را بر اساس پرونده بسازید.'}</p>
      </div>}
      {error&&<p role="alert">{error}</p>}
    <form className="coach-add-action" onSubmit={event=>{event.preventDefault();void add(false);}}>
      <label>عنوان اقدام تازه<input value={title} onChange={event=>setTitle(event.target.value)} maxLength={160} required/></label>
      <button type="submit" disabled={Boolean(busy)||loading||!title.trim()}>افزودن</button>
    </form>
    {loading?<p role="status">در حال بارگیری اقدام‌ها…</p>:tasks.length>0?<ul className="coach-actions">
      {tasks.map(task=><li key={task.id} data-completed={task.is_completed}>
        <label>
          <input type="checkbox" checked={task.is_completed} disabled={Boolean(busy)} onChange={()=>void toggle(task)}/>
          <span><BidiText text={task.title}/></span>
          <small>{task.is_completed?'انجام شد':categories[task.category]+' · '+priorities[task.priority]}</small>
        </label>
        <p className="action-effect">{actionEffects[task.category]??actionEffects.planning}</p>
      </li>)}
    </ul>:!error&&<p>هنوز اقدامی ثبت نشده است.</p>}
    </section>
    <WorksheetPanel csrf={csrf} onActions={()=>{
      window.dispatchEvent(new Event('coach-context-updated'));
      void coachApi<{items:ActionTask[]}>('actions')
        .then(data=>setTasks(data.items)).catch(cause=>setError(requestError(cause)));
    }}/>
  </>;
}

export function CoachPanel({section,csrf,exitGuard,hasAssessment}:{section:CoachSection;csrf?:string;exitGuard?:AssessmentExitGuard;hasAssessment?:boolean}){
  if(!csrf)return <p>برای استفاده از این بخش <a href="/login">وارد حساب شوید</a>.</p>;
  if(section==='profile')return <ProfilePanel csrf={csrf} hasAssessment={hasAssessment}/>;
  if(section==='assessment')return <AssessmentPanel csrf={csrf} exitGuard={exitGuard}/>;
  return <ActionsPanel csrf={csrf}/>;
}
