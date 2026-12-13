'use client';

import {useEffect,useRef,useState,type FormEvent} from 'react';
import {api,HistoryFailure,type CoachCard,type ChatUiCard} from '../history/client';
import {MoneyField,tomanLabel} from './money-field';
import {BidiText} from './answer-markdown';
import {MyReviews} from './review-panels';
import ModalShell from './modal-shell';
import {DocumentPanel} from './document-panel';
import {MemarChatCard,MemarProfile,WorksheetPanel} from './memar-panels';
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
  const [context,setContext]=useState<{identity:string;score?:number;tasks?:ContextTask[];hasAssessment?:boolean}>();
  useEffect(()=>{
    if(!identity)return;
    const owner=identity;
    const controller=new AbortController();
    let version=0;
    async function refresh(){
      const request=++version;
      const [profile,actions,assessments]=await Promise.allSettled([
        coachApi<ProfileData>('profile','GET',undefined,undefined,controller.signal),
        coachApi<{items:ContextTask[]}>('actions','GET',undefined,undefined,controller.signal),
        coachApi<{items:PackCard[]}>('assessments/packs','GET',undefined,undefined,controller.signal),
      ]);
      if(controller.signal.aborted||request!==version)return;
      setContext({identity:owner,score:profile.status==='fulfilled'?profile.value.snapshot?.computed_metrics.score:undefined,
        hasAssessment:assessments.status==='fulfilled'&&assessments.value.items.some(pack=>pack.latest_result),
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
  const priority=['high','medium','low'].map(level=>tasks?.find(task=>task.priority===level&&!task.is_completed)).find(Boolean);
  const cutoff=Date.now()-7*24*60*60*1000;
  const weekly=tasks?.filter(task=>Date.parse(task.created_at)>=cutoff||Date.parse(task.completed_at??'')>=cutoff);
  const completed=weekly?.filter(task=>task.is_completed).length;
  return <div className="context-strip" aria-label="خلاصهٔ وضعیت مالی">
    <button className="coach-chip" type="button" onClick={()=>onNavigate('profile')}>
      سلامت · {context?.score?.toLocaleString('fa-IR')??'—'}
    </button>
    <button className="coach-chip" type="button" onClick={()=>onNavigate('actions')}>
      اولویت فعلی · <BidiText text={priority?.title??'—'}/>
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
type Unit='toman'|'rial';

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

function requestError(error:unknown){
  if(error instanceof HistoryFailure){
    if(error.status===401||error.status===403)return 'نشست را دوباره از صفحهٔ ورود تأیید کنید.';
    if(error.status===422)return 'مقادیر واردشده را بررسی کنید.';
    if(error.status===409)return 'نسخهٔ ذخیره‌شده تغییر کرده یا آزمون ثبت شده است. صفحه را بازخوانی کنید.';
  }
  return 'ارتباط با سرور برقرار نشد. دوباره تلاش کنید.';
}

const amountFields={
  monthly_income:'درآمد ماهانه',
  monthly_expenses:'هزینهٔ ماهانه بدون اقساط',
  monthly_installments:'اقساط ماهانه',
  emergency_fund:'موجودی صندوق اضطراری',
} as const;
type AmountField=keyof typeof amountFields;
type Amounts=Record<AmountField,string>;
const emptyAmounts:Amounts={monthly_income:'',monthly_expenses:'',monthly_installments:'',emergency_fund:''};
type Metrics={dti:number|null;savings_rate:number|null;emergency_coverage_months:number|null;status:string;score:number};
type ProfileData={snapshot:{currency_input_unit:Unit;computed_metrics:Metrics}|null;
  amounts?:Record<`${AmountField}_toman`,string>;
  analytics?:{stages:{id:string;title:string}[];current_stage:string|null;monthly_surplus_toman:string|null}};

function Status({status}:{status:string}){
  return <span className="coach-status" data-status={status}>{status}</span>;
}

function ProfilePanel({csrf}:{csrf:string}){
  const editor=useRef<HTMLDialogElement>(null);
  const documents=useRef<HTMLDialogElement>(null);
  const [detailsTarget,setDetailsTarget]=useState<HTMLDivElement|null>(null);
  const [profile,setProfile]=useState<ProfileData>();
  const [amounts,setAmounts]=useState<Amounts>(emptyAmounts);
  const [unit,setUnit]=useState<Unit>('toman');
  const [metrics,setMetrics]=useState<Metrics|null>(null);
  const [reviewRefresh,setReviewRefresh]=useState(0);
  const [loading,setLoading]=useState(true);
  const [loaded,setLoaded]=useState(false);
  const [busy,setBusy]=useState(false);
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
    if(data.snapshot&&data.amounts){
      const originalUnit=data.snapshot.currency_input_unit;
      const factor=originalUnit==='rial'?10n:1n;
      setUnit(originalUnit);
      setAmounts({
        monthly_income:String(BigInt(data.amounts.monthly_income_toman)*factor),
        monthly_expenses:String(BigInt(data.amounts.monthly_expenses_toman)*factor),
        monthly_installments:String(BigInt(data.amounts.monthly_installments_toman)*factor),
        emergency_fund:String(BigInt(data.amounts.emergency_fund_toman)*factor),
      });
    }
  }
  useEffect(()=>{
    const controller=new AbortController();
    void coachApi<ProfileData>('profile','GET',undefined,undefined,controller.signal)
      .then(data=>{show(data);setLoaded(true);})
      .catch(error=>{if(!controller.signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  async function save(event:FormEvent){
    event.preventDefault();
    if(busy)return;
    setBusy(true);setError('');setToast('');
    try{
      show(await coachApi<ProfileData>('profile','POST',{...amounts,currency_input_unit:unit},csrf));
      editor.current?.close();
      setToast('اعداد مالی ثبت شدند.');refresh(false);
    }catch(error){setError(requestError(error));}
    finally{setBusy(false);}
  }
  function refresh(reload=true){
    window.dispatchEvent(new Event('coach-context-updated'));
    setReviewRefresh(value=>value+1);
    if(reload)void coachApi<ProfileData>('profile').then(show).catch(cause=>setError(requestError(cause)));
  }
  const stages=profile?.analytics?.stages??[];
  const cash=profile?.amounts&&profile.analytics?.monthly_surplus_toman!=null?[
    ['درآمد',profile.amounts.monthly_income_toman],['هزینه',profile.amounts.monthly_expenses_toman],
    ['اقساط',profile.amounts.monthly_installments_toman],['مازاد',profile.analytics.monthly_surplus_toman],
  ]:[];
  const scale=Math.max(1,...cash.map(([,value])=>Math.abs(Number(value))));
  return <>
    <div className="coach-controls dashboard-heading">
      <button type="button" className="primary" disabled={!loaded} onClick={()=>editor.current?.showModal()}>ویرایش اعداد مالی</button>
      <button type="button" className="secondary" onClick={()=>documents.current?.showModal()}>ورود از اکسل / سند</button>
    </div>
    <ModalShell ref={documents} className="coach-overlay" aria-label="ورود از اکسل یا سند">
      <form method="dialog"><button className="secondary">بستن</button></form>
      <DocumentPanel csrf={csrf} onApplied={()=>{documents.current?.close();setToast('سند ثبت شد.');refresh();}}/>
    </ModalShell>
    {toast&&<p className="finance-toast" role="status">{toast}</p>}
    {loading&&<p role="status">در حال بارگیری وضعیت مالی…</p>}
    {error&&<p role="alert">{error}</p>}
    <ModalShell ref={editor} className="coach-overlay coach-drawer" aria-label="ویرایش اعداد مالی">
      <form method="dialog"><button className="secondary" disabled={busy}>بستن</button></form>
      {error&&<p role="alert">{error}</p>}
      {loaded&&!metrics&&<form className="coach-form" onSubmit={save}>
      <fieldset disabled={busy}>
        <legend>مبالغ وضعیت مالی</legend>
        <label>واحد ورود مبالغ<select value={unit} onChange={event=>{setUnit(event.target.value as Unit);}}>
          <option value="toman">تومان</option><option value="rial">ریال</option>
        </select></label>
        <div className="coach-fields">
          {(Object.keys(amountFields) as AmountField[]).map(field=><MoneyField key={field}
            label={amountFields[field]} value={amounts[field]} unit={unit} slider={field!=='emergency_fund'} required
            onChange={value=>setAmounts(current=>({...current,[field]:value}))}/>)}
        </div>
        <button type="submit">{busy?'در حال ثبت…':'ثبت وضعیت مالی'}</button>

      </fieldset>
    </form>}

      <div ref={setDetailsTarget}/>
    </ModalShell>
    <div className="dashboard-grid dashboard-overview">
      <section className="dashboard-card">
        <h3>امتیاز سلامت مالی</h3>
        <svg className="health-gauge" role="img" aria-label={metrics?'امتیاز '+number.format(metrics.score):'امتیاز ثبت نشده'}
          viewBox="0 0 120 120">
          <circle cx="60" cy="60" r="48" stroke="#e2e8f0" strokeWidth="9" fill="none"/>
          {metrics&&<circle cx="60" cy="60" r="48" fill="none" stroke={metrics.status==='سبز'?'#059669':metrics.status==='زرد'?'#d97706':'#dc2626'}
            strokeWidth="9" strokeLinecap="round" pathLength="100" strokeDasharray={metrics.score+' 100'} transform="rotate(-90 60 60)"/>}
          <text x="60" y="60" dominantBaseline="middle" textAnchor="middle">{metrics?number.format(metrics.score):'—'}</text>
        </svg>
        <div className="gauge-caption">از <bdi dir="ltr">۱۰۰</bdi>{metrics&&<Status status={metrics.status}/>}</div>
      </section>
      <section className="dashboard-card">
        <h3>پلکان توانمندی مالی</h3>
        <ol className="capability-stages">{stages.map(stage=><li key={stage.id}
          aria-current={stage.id===profile?.analytics?.current_stage?'step':undefined}>{stage.title}</li>)}</ol>
      </section>
      <section className="dashboard-card">
        <h3>جریان نقد ماهانه</h3>
        {cash.length?<dl className="cash-flow">{cash.map(([label,value])=><div key={label}>
          <dt>{label}</dt><dd><BidiText text={tomanLabel(BigInt(value))}/></dd>
          <svg aria-hidden="true" viewBox="0 0 100 8" preserveAspectRatio="none">
            <rect width="100" height="8" fill="#e2e8f0"/>
            <rect width={100*Math.abs(Number(value))/scale} height="8" fill={Number(value)<0?'#dc2626':'#1d4ed8'}/>
          </svg>
        </div>)}</dl>:<p>با ثبت درآمد و هزینه، نمودار نمایش داده می‌شود.</p>}
      </section>
    </div>
    {loaded&&<MemarProfile csrf={csrf} refresh={reviewRefresh} onSave={()=>{editor.current?.close();setToast('اعداد مالی ثبت شدند.');refresh();}} editTarget={detailsTarget}
      indicators={<>
        <div><dt>نسبت قسط به درآمد</dt><dd><bdi dir="ltr">{metrics?.dti==null?'—':percent(metrics.dti)}</bdi></dd></div>
        <div><dt>نرخ پس‌انداز</dt><dd><bdi dir="ltr">{metrics?.savings_rate==null?'—':percent(metrics.savings_rate)}</bdi></dd></div>
        <div><dt>پوشش صندوق اضطراری</dt><dd>{metrics?.emergency_coverage_months==null?'—':<><bdi dir="ltr">{number.format(metrics.emergency_coverage_months)}</bdi> ماه</>}</dd></div>
      </>}/>}
    {loaded&&<details className="dashboard-card financial-details"><summary>بررسی متخصص</summary>
      <MyReviews key={reviewRefresh} csrf={csrf} sourceType="profile_risk" canRequest={Boolean(metrics)}/>
    </details>}
  </>;
}

type Question={id:string;text:string;group?:string;choices?:Record<string,string>};
type PackCard={pack_code:string;title:string;description:string;renderer_type:string;completion_status:'draft'|'submitted'|null;
  question_count:number;latest_result:Score|null;latest_submitted_at:string|null};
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

function PackResult({score,title,compact=false,onPrompt}:{score:Score;title:string;compact?:boolean;onPrompt?:()=>void}){
  const dimensions=Object.entries(score.dimension_scores??{}).map(([id,value])=>
    ({id,label:dimensionLabels[id]??id,score:value}));
  const radar=score.axes?score as RadarResult:dimensions.length>=3?{
    axes:dimensions,max:100,domains:dimensions,
    strongest:dimensions.filter(axis=>axis.score===Math.max(...dimensions.map(item=>item.score))).map(axis=>axis.label),
    weakest:dimensions.filter(axis=>axis.score===Math.min(...dimensions.map(item=>item.score))).map(axis=>axis.label),
  }:null;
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
    {radar&&<RadarWheelChart compact title={title} result={radar}/>}
    <div className="assessment-summary">
      <h3>آخرین ارزیابی</h3>
      <h4>{title}</h4>
      {summary}
      {radar&&<p>اولویت بررسی · {radar.weakest.join('، ')}</p>}
      {onPrompt&&<button type="button" className="secondary" onClick={onPrompt}>تحلیل در چت</button>}
    </div>
  </>;
  return <>{radar&&<RadarWheelChart title={title} result={radar}/>}{summary}</>;
}

function AssessmentPanel({csrf,onPrompt}:{csrf:string;onPrompt?:(prompt:string)=>void}){
  const [packs,setPacks]=useState<PackCard[]>([]);
  const [selection,setSelection]=useState('');
  const [saving,setSaving]=useState(false);
  const [error,setError]=useState('');
  const [loading,setLoading]=useState(true);
  useEffect(()=>{
    const controller=new AbortController();
    void coachApi<{items:PackCard[]}>('assessments/packs','GET',undefined,undefined,controller.signal)
      .then(({items})=>setPacks(items))
      .catch(error=>{if(!controller.signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  const latest=packs.filter(pack=>pack.latest_result&&pack.latest_submitted_at)
    .sort((left,right)=>Date.parse(right.latest_submitted_at!)-Date.parse(left.latest_submitted_at!))[0];
  const selected=packs.find(pack=>pack.pack_code===selection);
  if(selected)return <section className="assessment-wizard">
    <button type="button" className="secondary" disabled={saving} onClick={()=>setSelection('')}>بازگشت به آزمون‌ها</button>
    <PackAttempt key={selection} csrf={csrf} pack={selection} onSaving={setSaving}
      onStatus={(status,score,submittedAt)=>setPacks(current=>current.map(item=>item.pack_code===selection?
        {...item,completion_status:status,...(score&&submittedAt?{latest_result:score,latest_submitted_at:submittedAt}:{})}:item))}/>
  </section>;
  return <>
    {loading&&<p role="status">در حال بارگیری بسته‌ها…</p>}
    {error&&<p role="alert">{error}</p>}
    {!loading&&<section className="assessment-overview" aria-label="آخرین ارزیابی">
      {latest?.latest_result?<PackResult compact score={latest.latest_result} title={packTitle(latest.pack_code,latest.title)}
        onPrompt={onPrompt?()=>onPrompt('نتیجهٔ آخرین آزمون من، «'+packTitle(latest.pack_code,latest.title)+'»، را با وضعیت فعلی داشبورد و شکاف‌های اولویت‌دار جمع‌بندی کن و سه گام عملی فوری پیشنهاد بده.'):undefined}/>
        :<div className="assessment-summary"><h3>آخرین ارزیابی</h3><p>هنوز ارزیابی ثبت نشده است.</p></div>}
    </section>}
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

function PackAttempt({csrf,pack,onStatus,onSaving}:{
  csrf:string;pack:string;onStatus:(status:'draft'|'submitted',score?:Score,submittedAt?:string)=>void;onSaving:(saving:boolean)=>void;
}){
  const query='?pack_code='+pack;
  const [step,setStep]=useState(0);
  const [previous,setPrevious]=useState<Score|null>(null);
  const [assessment,setAssessment]=useState<Assessment|null>(null);
  const [answers,setAnswers]=useState<Record<string,string>>({});
  const [score,setScore]=useState<Score|null>(null);
  const [loading,setLoading]=useState(true);
  const [pending,setPending]=useState(0);
  const [saved,setSaved]=useState(false);
  const [submitting,setSubmitting]=useState(false);
  const [error,setError]=useState('');
  const revision=useRef(0);
  const latestAnswers=useRef<Record<string,string>>({});
  const queue=useRef(Promise.resolve());
  const failed=useRef(false);
  const inFlight=useRef(0);
  useEffect(()=>{
    const controller=new AbortController();
    const signal=controller.signal;
    void coachApi<{assessment:Assessment;draft:Draft|null;attempt:{computed_result_json:Score}|null}>(
      'assessments/packs/'+pack,'GET',undefined,undefined,signal
    ).then(({assessment:active,draft,attempt})=>{
      const currentDraft=draft?.questions_json?draft:null;
      setAssessment(currentDraft??active);
      if(currentDraft){
        latestAnswers.current=currentDraft.answers_json;setAnswers(currentDraft.answers_json);
        revision.current=currentDraft.revision;setSaved(true);
        const firstMissing=currentDraft.questions_json.findIndex(question=>!currentDraft.answers_json[question.id]);
        setStep(firstMissing<0?currentDraft.questions_json.length-1:firstMissing);
      }else if(active.submitted_result)setScore(active.submitted_result);
      else if(attempt)setPrevious(attempt.computed_result_json);
    }).catch(error=>{if(!signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[pack]);
  function saveAnswer(id:string,answer:string){
    if(!assessment)return;
    const updated={...latestAnswers.current,[id]:answer};
    latestAnswers.current=updated;
    setAnswers(updated);setSaved(false);setPending(value=>value+1);
    inFlight.current++;
    onSaving(true);
    queue.current=queue.current.then(async ()=>{
      try{
        if(failed.current)return;
        const {draft}=await coachApi<{draft:Draft}>('assessments/draft'+query,'PUT',{
          version_code:assessment.version_code,revision:revision.current,answers:updated,
        },csrf);
        revision.current=draft.revision;
        onStatus('draft');
        if(latestAnswers.current===updated)setSaved(true);
      }catch(error){
        failed.current=true;
        setError(requestError(error)+' پاسخ‌های تأییدشده پس از بازخوانی بازیابی می‌شوند.');
      }finally{
        inFlight.current--;
        setPending(value=>value-1);
        if(inFlight.current===0)onSaving(false);
      }
    });
  }
  async function submit(event:FormEvent){
    event.preventDefault();
    if(!assessment||pending||!saved||submitting)return;
    setSubmitting(true);setError('');onSaving(true);
    try{
      const data=await coachApi<{attempt:{computed_result_json:Score;submitted_at:string}}>('assessments/submit'+query,'POST',{
        version_code:assessment.version_code,revision:revision.current,
      },csrf);
      setScore(data.attempt.computed_result_json);
      window.dispatchEvent(new Event('coach-context-updated'));
      onStatus('submitted',data.attempt.computed_result_json,data.attempt.submitted_at);
    }catch(error){setError(requestError(error));}
    finally{setSubmitting(false);onSaving(false);}
  }
  const last=assessment?step===assessment.questions_json.length-1:false;
  return <>
    {loading&&<p role="status">در حال بارگیری آزمون…</p>}
    {error&&<p role="alert">{error}</p>}
    {score?<div className="coach-result" role="status">
      <strong>نتیجهٔ ثبت‌شده</strong>
      <PackResult score={score} title={packTitle(pack,assessment?.title??'نتیجهٔ آزمون')}/>
    </div>:assessment?<form className="coach-form" onSubmit={submit}>
      <h3>{packTitle(pack,assessment.title)}</h3>
      <label>سؤال {number.format(step+1)} از {number.format(assessment.questions_json.length)}
        <progress value={assessment.questions_json.filter(question=>answers[question.id]!==undefined).length}
          max={assessment.questions_json.length}/>
      </label>
      {previous&&<details><summary>نتیجهٔ نسخهٔ پیشین</summary>
        <PackResult score={previous} title={packTitle(pack,assessment.title)}/></details>}
      {assessment.questions_json.slice(step,step+1).map(question=><fieldset key={question.id} disabled={submitting||Boolean(error&&!saved)}>
        <legend><BidiText text={question.group?financialDisplayLabel(question.group+' · '+question.text):financialDisplayLabel(question.text)}/></legend>
        {assessment.renderer_type==='radar_6'&&<label>
          میزان رضایت <bdi dir="ltr">{answers[question.id]===undefined?'انتخاب نشده':number.format(Number(answers[question.id]))}</bdi>
          <input type="range" min="0" max="100" step="5" value={answers[question.id]??'50'}
            onChange={event=>saveAnswer(question.id,event.target.value)}/>
          {answers[question.id]===undefined&&<button type="button" className="secondary"
            onClick={()=>saveAnswer(question.id,'50')}>ثبت ۵۰</button>}
        </label>}
        {Object.entries(question.choices??{}).map(([id,label])=><label className="coach-choice" key={id}>
          <input type="radio" name={question.id} value={id} checked={answers[question.id]===id}
            onChange={()=>saveAnswer(question.id,id)}/><BidiText text={label}/>
        </label>)}
      </fieldset>)}
      {last&&assessment.renderer_type==='ladder_5'&&<label>یادداشت کوتاه
        <textarea maxLength={500} disabled={submitting} value={answers._note??''}
          onChange={event=>setAnswers(current=>({...current,_note:event.target.value}))}
          onBlur={event=>{if((latestAnswers.current._note??'')!==event.target.value)saveAnswer('_note',event.target.value);}}/>
      </label>}
      <div className="coach-form-footer">
        <button type="button" className="secondary" disabled={step===0||submitting}
          onClick={()=>setStep(value=>value-1)}>قبلی</button>
        {last?<button type="submit" disabled={submitting||pending>0||!saved||assessment.questions_json.some(q=>!answers[q.id])}>
          {submitting?'در حال ثبت…':'ثبت نهایی آزمون'}
        </button>:<button type="button" disabled={!answers[assessment.questions_json[step]?.id]}
          onClick={()=>setStep(value=>value+1)}>بعدی</button>}
        <span role="status">{pending?'در حال ذخیره…':saved?'ذخیره شد':''}</span>
      </div>
    </form>:!loading&&!error&&<p>آزمون فعالی در دسترس نیست.</p>}
    {!loading&&<MyReviews key={score?'submitted':'draft'} csrf={csrf} sourceType="assessment"
      sourceId={assessment?.version_code} canRequest={Boolean(score&&assessment)}/>}
  </>;
}

type ActionTask={id:string;title:string;category:string;priority:string;is_completed:boolean};
const categories:Record<string,string>={budget:'بودجه',debt:'بدهی',savings:'پس‌انداز',emergency:'صندوق اضطراری',planning:'برنامه‌ریزی'};
const priorities:Record<string,string>={high:'اولویت بالا',medium:'اولویت متوسط',low:'اولویت کم'};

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
  return <>
    <section className="actions-card">
      <div className="actions-heading">
        <h3>اقدام‌ها</h3>
        <button type="button" className="secondary" disabled={Boolean(busy)||loading} onClick={()=>void add(true)}>ساخت برنامهٔ پیشنهادی</button>
      </div>
      {error&&<p role="alert">{error}</p>}
    <form className="coach-add-action" onSubmit={event=>{event.preventDefault();void add(false);}}>
      <label>عنوان اقدام تازه<input value={title} onChange={event=>setTitle(event.target.value)} maxLength={160} required/></label>
      <button type="submit" disabled={Boolean(busy)||loading||!title.trim()}>افزودن</button>
    </form>
    {loading?<p role="status">در حال بارگیری اقدام‌ها…</p>:tasks.length>0?<ul className="coach-actions">
      {tasks.map(task=><li key={task.id}>
        <label>
          <input type="checkbox" checked={task.is_completed} disabled={Boolean(busy)} onChange={()=>void toggle(task)}/>
          <span><BidiText text={task.title}/></span>
          <small>{categories[task.category]} · {priorities[task.priority]}</small>
        </label>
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

export function CoachPanel({section,csrf,onPrompt}:{section:CoachSection;csrf?:string;onPrompt?:(prompt:string)=>void}){
  if(!csrf)return <p>برای استفاده از این بخش <a href="/login">وارد حساب شوید</a>.</p>;
  if(section==='profile')return <ProfilePanel csrf={csrf}/>;
  if(section==='assessment')return <AssessmentPanel csrf={csrf} onPrompt={onPrompt}/>;
  return <ActionsPanel csrf={csrf}/>;
}
