'use client';

import {useEffect,useRef,useState,type FormEvent} from 'react';
import {api,HistoryFailure,type CoachCard,type ChatUiCard} from '../history/client';
import {BidiText} from './answer-markdown';
import {MyReviews} from './review-panels';
import {DocumentPanel} from './document-panel';
import {MemarChatCard,MemarProfile,WorksheetPanel} from './memar-panels';
import {RadarWheelChart,type RadarResult} from './RadarWheelChart';
export {BidiText} from './answer-markdown';

export const coachTabs={
  chat:'چت مشاور',
  profile:'وضعیت مالی من',
  assessment:'آزمون سلامت',
  actions:'برنامه اقدام',
  admin:'پنل مدیریت',
  hr:'گزارش سازمانی HR',
  specialist:'کارتابل متخصص',
} as const;
export type CoachTab=keyof typeof coachTabs;
type CoachSection=Exclude<CoachTab,'chat'|'admin'|'hr'|'specialist'>;
type Unit='toman'|'rial';

const number=new Intl.NumberFormat('fa-IR',{maximumFractionDigits:2});
const percent=new Intl.NumberFormat('fa-IR',{style:'percent',maximumFractionDigits:1});

export function ChatUiCards({cards,onNavigate,onAdd,csrf}:{
  cards:readonly ChatUiCard[];onNavigate?:(tab:CoachTab)=>void;onAdd?:()=>void;csrf?:string;
}){
  const [actionState,setActionState]=useState<'idle'|'pending'|'saved'|'failed'>('idle');

  async function add(card:Extract<ChatUiCard,{kind:'action_30d'}>){
    if(!csrf||actionState==='pending'||actionState==='saved')return;
    setActionState('pending');
    try{
      await api('actions','POST',{title:card.title,category:card.category,priority:'medium',source:'chat'},undefined,csrf);
      setActionState('saved');
      onAdd?.();
    }catch{setActionState('failed');}
  }

  return <div dir="rtl" data-testid="chat-ui-cards">
    {cards.map(card=>{
      if(card.kind==='financial_health'){
        const rows=[
          ['نسبت قسط به درآمد',card.dti==null?null:percent.format(card.dti)],
          ['نرخ پس‌انداز',card.savings_rate==null?null:percent.format(card.savings_rate)],
          ['پوشش اضطراری',card.emergency_coverage_months==null?null:number.format(card.emergency_coverage_months)+' ماه'],
          ['امتیاز سلامت مالی',card.score==null?null:number.format(card.score)],
          ['کسری هدف پس‌انداز',card.savings_shortfall_toman?number.format(BigInt(card.savings_shortfall_toman))+' تومان':null],
        ];
        return <section key={card.kind} className="coach-result" dir="rtl">
          <strong>{card.origin==='message'?'شاخص‌های این پیام':'شاخص‌های پروفایل مالی'}</strong>
          {card.status&&<Status status={card.status}/>}
          <dl className="coach-metrics">
            {rows.map(([label,value])=>value!==null&&<div key={label}><dt>{label}</dt><dd><bdi>{value}</bdi></dd></div>)}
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
        <strong>اقدام پیشنهادی <bdi>۳۰</bdi>روزه</strong>
        <span><BidiText text={card.title}/></span>
        {csrf&&<button type="button" className="secondary" disabled={actionState==='pending'||actionState==='saved'}
          onClick={()=>void add(card)}>{actionState==='saved'?'اضافه شد':actionState==='pending'?'در حال افزودن…':'افزودن به چک‌لیست'}</button>}
        {actionState==='failed'&&<span role="alert">افزودن اقدام انجام نشد. دوباره تلاش کنید.</span>}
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
  return await api(path,method,payload,signal,csrf) as T;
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
  amounts?:Record<`${AmountField}_toman`,string>};

function amountInToman(value:string,unit:Unit):bigint|null{
  const cleaned=value.trim().replace(/[۰-۹٠-٩]/gu,c=>String(c.charCodeAt(0)%16))
    .replaceAll('٬',',').replaceAll('٫','.').replaceAll('ي','ی').replace(/\s+/gu,' ').toLowerCase();
  if(cleaned.length>128)return null;
  const match=/^\+?((?:[0-9]{1,3}([ ,_])[0-9]{3}(?:\2[0-9]{3})*|[0-9]+)(?:\.[0-9]+)?)\s*(هزار|میلیون|میلیارد)?\s*(ریال|تومان|rial|toman)?$/u.exec(cleaned);
  if(!match)return null;
  const [whole,fraction='']=match[1].replace(/[ ,_]/gu,'').split('.');
  const scale=match[3]==='میلیارد'?1_000_000_000n:match[3]==='میلیون'?1_000_000n:match[3]==='هزار'?1000n:1n;
  const rial=match[4]?['ریال','rial'].includes(match[4]):unit==='rial';
  const base=10n**BigInt(fraction.length)*(rial?10n:1n);
  const amount=(BigInt(whole+fraction)*scale+base/2n)/base;
  return amount<=9223372036854775807n?amount:null;
}

export function tomanLabel(value:bigint){
  const words=[];
  for(const [scale,label] of [[1_000_000_000n,'میلیارد'],[1_000_000n,'میلیون'],[1000n,'هزار']] as const){
    const part=value/scale;
    if(part)words.push(`${number.format(part)} ${label}`);
    value%=scale;
  }
  if(value||!words.length)words.push(number.format(value));
  return words.join(' و ')+' تومان';
}

function Status({status}:{status:string}){
  return <span className="coach-status" data-status={status}>{status}</span>;
}

function ProfilePanel({csrf}:{csrf:string}){
  const [amounts,setAmounts]=useState<Amounts>(emptyAmounts);
  const [unit,setUnit]=useState<Unit>('toman');
  const [metrics,setMetrics]=useState<Metrics|null>(null);
  const [reviewRefresh,setReviewRefresh]=useState(0);
  const [loading,setLoading]=useState(true);
  const [loaded,setLoaded]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [saved,setSaved]=useState(false);
  function show(data:ProfileData){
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
    setBusy(true);setError('');setSaved(false);
    try{
      show(await coachApi<ProfileData>('profile','POST',{...amounts,currency_input_unit:unit},csrf));
      setSaved(true);setReviewRefresh(value=>value+1);
    }catch(error){setError(requestError(error));}
    finally{setBusy(false);}
  }
  return <>
    <h2>وضعیت مالی من</h2>
    <DocumentPanel csrf={csrf} onApplied={()=>{setReviewRefresh(value=>value+1);
      void coachApi<ProfileData>('profile').then(show).catch(cause=>setError(requestError(cause)));
    }}/>
    {loading&&<p role="status">در حال بارگیری وضعیت مالی…</p>}
    {error&&<p role="alert">{error}</p>}
    {loaded&&<form className="coach-form" onSubmit={save}>
      <fieldset disabled={busy}>
        <legend>مبالغ وضعیت مالی</legend>
        <label>واحد ورود مبالغ<select value={unit} onChange={event=>{setUnit(event.target.value as Unit);setSaved(false);}}>
          <option value="toman">تومان</option><option value="rial">ریال</option>
        </select></label>
        <div className="coach-fields">
          {(Object.keys(amountFields) as AmountField[]).map(field=>{
            const value=amountInToman(amounts[field],unit);
            return <label key={field}>{amountFields[field]}
              <input value={amounts[field]} maxLength={128} required onChange={event=>{
                setAmounts({...amounts,[field]:event.target.value});setSaved(false);
              }}/>
              {value!==null&&<small><BidiText text={tomanLabel(value)}/></small>}
            </label>;
          })}
        </div>
        <button type="submit">{busy?'در حال ثبت…':'ثبت وضعیت مالی'}</button>
        {saved&&<span role="status">ذخیره شد</span>}
      </fieldset>
    </form>}
    {metrics&&<dl className="coach-metrics">
      <div><dt>نسبت قسط به درآمد</dt><dd><bdi>{metrics.dti===null?'—':percent.format(metrics.dti)}</bdi></dd></div>
      <div><dt>نرخ پس‌انداز</dt><dd><bdi>{metrics.savings_rate===null?'—':percent.format(metrics.savings_rate)}</bdi></dd></div>
      <div><dt>پوشش صندوق اضطراری</dt><dd><bdi>{metrics.emergency_coverage_months===null?'—':number.format(metrics.emergency_coverage_months)}</bdi> ماه</dd></div>
      <div><dt>وضعیت سلامت مالی</dt><dd><Status status={metrics.status}/></dd></div>
    </dl>}
    {loaded&&<MemarProfile csrf={csrf} refresh={reviewRefresh} onSave={()=>{setReviewRefresh(value=>value+1);
      void coachApi<ProfileData>('profile').then(show).catch(cause=>setError(requestError(cause)));
    }}/>}
    {loaded&&<MyReviews key={reviewRefresh} csrf={csrf} sourceType="profile_risk" canRequest={Boolean(metrics)}/>}
  </>;
}

type Question={id:string;text:string;group?:string;choices?:Record<string,string>};
type PackCard={pack_code:string;title:string;description:string;renderer_type:string;completion_status:'draft'|'submitted'|null};
type Assessment={version_code:string;title:string;renderer_type:string;questions_json:Question[];submitted_result?:Score|null};
type Draft=Assessment&{revision:number;answers_json:Record<string,string>};
type Score={score?:number;status?:string;selected_title?:string;system_title?:string;stage_difference?:number;
  total?:number;allocation?:{equity:number;fixed_income:number}}&Partial<RadarResult>;

function PackResult({score,title}:{score:Score;title:string}){
  return <>
    {score.axes&&<RadarWheelChart title={title} result={score as RadarResult}/>}
    {score.score!==undefined&&<span><bdi>{number.format(score.score)}</bdi> از <bdi>۱۰۰</bdi></span>}
    {score.status&&<Status status={score.status}/>}
    {score.selected_title&&<p>پلهٔ انتخابی · {score.selected_title}</p>}
    {score.system_title&&<p>پلهٔ محاسبه‌شده · {score.system_title}
      {score.stage_difference===0?' (یکسان با انتخاب شما)':null}
      {score.stage_difference!==undefined&&score.stage_difference!==null&&score.stage_difference!==0&&
        <> (انتخاب شما {number.format(Math.abs(score.stage_difference))} پله
          {score.stage_difference>0?' بالاتر':' پایین‌تر'} است)</>}
    </p>}
    {score.allocation&&<p>امتیاز <bdi>{number.format(score.total??0)}</bdi> ·
      سهامی <bdi>{number.format(score.allocation.equity)}٪</bdi> ·
      درآمد ثابت <bdi>{number.format(score.allocation.fixed_income)}٪</bdi></p>}
  </>;
}

function AssessmentPanel({csrf}:{csrf:string}){
  const [packs,setPacks]=useState<PackCard[]>([]);
  const [selection,setSelection]=useState('');
  const [saving,setSaving]=useState(false);
  const [error,setError]=useState('');
  const [loading,setLoading]=useState(true);
  useEffect(()=>{
    const controller=new AbortController();
    void coachApi<{items:PackCard[]}>('assessments/packs','GET',undefined,undefined,controller.signal)
      .then(({items})=>{setPacks(items);setSelection(items[0]?.pack_code??'');})
      .catch(error=>{if(!controller.signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  return <>
    <h2>آزمون سلامت</h2>
    {loading&&<p role="status">در حال بارگیری بسته‌ها…</p>}
    {error&&<p role="alert">{error}</p>}
    {!loading&&!error&&!packs.length&&<p>آزمون فعالی در دسترس نیست.</p>}
    <div className="coach-metrics" aria-label="بسته‌های آزمون">
      {packs.map(pack=><button type="button" className={selection===pack.pack_code?undefined:'secondary'} key={pack.pack_code}
        aria-pressed={selection===pack.pack_code} disabled={saving} onClick={()=>setSelection(pack.pack_code)}>
        <strong>{pack.title}</strong>
        {pack.description&&<span> · {pack.description}</span>}
        {pack.completion_status&&<span> · {pack.completion_status==='submitted'?'تکمیل شده':'در حال تکمیل'}</span>}
      </button>)}
    </div>
    {selection&&<PackAttempt key={selection} csrf={csrf} pack={selection} onSaving={setSaving}
      onStatus={status=>setPacks(current=>current.map(item=>item.pack_code===selection?
        {...item,completion_status:status}:item))}/>}
  </>;
}

function PackAttempt({csrf,pack,onStatus,onSaving}:{
  csrf:string;pack:string;onStatus:(status:'draft'|'submitted')=>void;onSaving:(saving:boolean)=>void;
}){
  const query='?pack_code='+pack;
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
      const data=await coachApi<{attempt:{computed_result_json:Score}}>('assessments/submit'+query,'POST',{
        version_code:assessment.version_code,revision:revision.current,
      },csrf);
      setScore(data.attempt.computed_result_json);
      onStatus('submitted');
    }catch(error){setError(requestError(error));}
    finally{setSubmitting(false);onSaving(false);}
  }
  return <>
    {loading&&<p role="status">در حال بارگیری آزمون…</p>}
    {error&&<p role="alert">{error}</p>}
    {score?<div className="coach-result" role="status">
      <strong>نتیجهٔ ثبت‌شده</strong>
      <PackResult score={score} title={assessment?.title??'نتیجهٔ آزمون'}/>
    </div>:assessment?<form className="coach-form" onSubmit={submit}>
      <h3>{assessment.title}</h3>
      {previous&&<details><summary>نتیجهٔ نسخهٔ پیشین</summary>
        <PackResult score={previous} title={assessment.title}/></details>}
      {assessment.questions_json.map((question,index)=><fieldset key={question.id} disabled={submitting||Boolean(error&&!saved)}>
        <legend><BidiText text={question.group?number.format(index+1)+' · '+question.group+' · '+question.text:question.text}/></legend>
        {assessment.renderer_type==='radar_6'&&<label>
          میزان رضایت <bdi>{answers[question.id]===undefined?'انتخاب نشده':number.format(Number(answers[question.id]))}</bdi>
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
      {assessment.renderer_type==='ladder_5'&&<label>یادداشت کوتاه
        <textarea maxLength={500} disabled={submitting} value={answers._note??''}
          onChange={event=>setAnswers(current=>({...current,_note:event.target.value}))}
          onBlur={event=>{if((latestAnswers.current._note??'')!==event.target.value)saveAnswer('_note',event.target.value);}}/>
      </label>}
      <div className="coach-form-footer">
        <button type="submit" disabled={submitting||pending>0||!saved||assessment.questions_json.some(q=>!answers[q.id])}>
          {submitting?'در حال ثبت…':'ثبت نهایی آزمون'}
        </button>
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
    }catch(error){setError(requestError(error));}
    finally{setBusy(null);}
  }
  async function toggle(task:ActionTask){
    if(busy)return;
    setBusy(task.id);setError('');
    try{
      const {item}=await coachApi<{item:ActionTask}>('actions/'+task.id,'PATCH',{is_completed:!task.is_completed},csrf);
      setTasks(old=>old.map(value=>value.id===item.id?item:value));
    }catch(error){setError(requestError(error));}
    finally{setBusy(null);}
  }
  return <>
    <h2>برنامه اقدام</h2>
    <WorksheetPanel csrf={csrf} onActions={()=>void coachApi<{items:ActionTask[]}>('actions')
      .then(data=>setTasks(data.items)).catch(cause=>setError(requestError(cause)))}/>
    {error&&<p role="alert">{error}</p>}
    <div className="coach-form-footer">
      <button type="button" disabled={Boolean(busy)||loading} onClick={()=>void add(true)}>ساخت برنامهٔ پیشنهادی</button>
    </div>
    <form className="coach-add-action" onSubmit={event=>{event.preventDefault();void add(false);}}>
      <label>عنوان اقدام تازه<input value={title} onChange={event=>setTitle(event.target.value)} maxLength={160} required/></label>
      <button type="submit" disabled={Boolean(busy)||loading||!title.trim()}>افزودن اقدام</button>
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
  </>;
}

export function CoachPanel({section,csrf}:{section:CoachSection;csrf?:string}){
  if(!csrf)return <p>برای استفاده از این بخش <a href="/login">وارد حساب شوید</a>.</p>;
  if(section==='profile')return <ProfilePanel csrf={csrf}/>;
  if(section==='assessment')return <AssessmentPanel csrf={csrf}/>;
  return <ActionsPanel csrf={csrf}/>;
}
