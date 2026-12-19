'use client';

import {useEffect,useRef,useState} from 'react';
import {Activity,CalendarCheck,Check,GraduationCap,Sparkles,Wallet,X} from 'lucide-react';
import {Button} from '../components/ui/button';
import {Badge} from '../components/ui/badge';
import {Card} from '../components/ui/card';
import {Progress} from '../components/ui/progress';
import {HistoryFailure,requestChatJson,failureLabel} from '../history/client';
import {cn} from '../lib/utils';
import {BidiText} from './answer-markdown';
import {amountInToman,CurrencyInput} from './money-field';
import {persianError} from './persian-errors';
import {academyHref} from './shell-icons';
import {panelFlags} from './panel-slots';
import {ModalActions,UnifiedModal} from './unified-modal';

type Health={kind:'financial_health';score:number;monthly_surplus_toman:string;dti:number|null;emergency_coverage_months:number|null};
export type TaskUpdate={id:string;is_completed:boolean;completed_at:string|null};
type Task=Pick<TaskUpdate,'id'|'is_completed'>&{title:string};
type Checklist={kind:'action_checklist';tasks:Task[]};
type Source={title:string;locator:string;direct_author:string|null;editorial_supervision:string|null};
type Quiz={kind:'micro_quiz';title:string;tip:string;question:string;options:string[];correct:number;
  explanation:string;lesson:[string,string,string];source:Source|null};
type Delta={kind:'snapshot_delta';event_type:string;label?:string;source:'chat'|'sms';previous_toman:string;new_toman:string;
  score_before:number|null;score_after:number|null;score_change:number|null};
type Clarification={kind:'clarification';options:string[]};
export type Widget=Health|Checklist|Quiz|Delta|Clarification;
export type CoachReply={reply:string;widgets:Widget[];needs_snapshot?:boolean;history?:{conversation_id:string;message_id:string}};
export type CoachTool='health'|'actions'|'lesson';
export type CoachCommand={question:string;idempotency_key:string;tool?:CoachTool|'onboarding';lesson?:string[];
  connected?:boolean;profile?:Record<string,string>;concern?:string;conversation_id?:string|null;clarification_message_id?:string};

const fa=new Intl.NumberFormat('fa-IR',{maximumFractionDigits:2});
const eventLabels:Record<string,string>={
  monthly_income:'درآمد ماهانه',monthly_expenses:'هزینهٔ ماهانه',monthly_installments:'اقساط ماهانه',
  total_debt:'کل بدهی',savings_balance:'موجودی صندوق پس‌انداز',savings_goal:'هدف خرید و پس‌انداز',
  emergency_fund:'صندوق اضطراری',reserve_deposit:'افزایش صندوق اضطراری',credit:'واریز بانکی',debit:'برداشت بانکی',
};
const codes=/^[a-z][a-z0-9-]{0,63}$/;
const amount=(value:unknown):value is string=>typeof value==='string'&&/^-?\d{1,32}$/.test(value);
const object=(value:unknown):value is Record<string,unknown>=>typeof value==='object'&&value!==null&&!Array.isArray(value);
const finite=(value:unknown):value is number=>typeof value==='number'&&Number.isFinite(value);
const score=(value:unknown)=>finite(value)&&Number.isInteger(value)&&value>=0&&value<=100;
const text=(value:unknown):value is string=>typeof value==='string'&&value.length<=2048;
function validTask(value:unknown):value is Task{
  return object(value)&&typeof value.id==='string'&&/^[a-f0-9]{32}$/.test(value.id)&&
    text(value.title)&&typeof value.is_completed==='boolean';
}
function validWidget(value:unknown):value is Widget{
  if(!object(value))return false;
  switch(value.kind){
    case 'financial_health':
      return score(value.score)&&amount(value.monthly_surplus_toman)&&
        [value.dti,value.emergency_coverage_months].every(metric=>metric===null||finite(metric)&&metric>=0);
    case 'action_checklist':
      return Array.isArray(value.tasks)&&value.tasks.length<=12&&value.tasks.every(validTask);
    case 'micro_quiz':
      return [value.title,value.tip,value.question,value.explanation].every(text)&&Array.isArray(value.options)&&
        (value.options.length===3&&value.options.every(text))&&finite(value.correct)&&Number.isInteger(value.correct)&&
        value.correct>=0&&value.correct<3&&Array.isArray(value.lesson)&&value.lesson.length===3&&
        value.lesson.every(item=>typeof item==='string'&&codes.test(item))&&
        (value.source===null||object(value.source)&&text(value.source.title)&&text(value.source.locator)&&
         [value.source.direct_author,value.source.editorial_supervision].every(item=>item===null||text(item)));
    case 'clarification':
      return Array.isArray(value.options)&&value.options.length>0&&value.options.length<=4&&value.options.every(text);
    case 'snapshot_delta':
      return typeof value.event_type==='string'&&Object.hasOwn(eventLabels,value.event_type)&&(value.label===undefined||text(value.label))&&
        (value.source==='chat'||value.source==='sms')&&amount(value.previous_toman)&&amount(value.new_toman)&&
        [value.score_before,value.score_after].every(item=>item===null||score(item))&&
        (value.score_change===null||finite(value.score_change)&&Number.isInteger(value.score_change)&&Math.abs(value.score_change)<=100);
    default:return false;
  }
}
export function decodeCoachReply(value:unknown):CoachReply|null{
  if(!object(value)||typeof value.reply!=='string'||!value.reply.trim()||value.reply.length>4000)return null;
  const history=value.history;
  const validId=(id:unknown):id is string=>typeof id==='string'&&/^[A-Za-z0-9_-]{1,64}$/.test(id);
  if(history!==undefined&&(!object(history)||!validId(history.conversation_id)||!validId(history.message_id)))return null;
  return {reply:value.reply,widgets:Array.isArray(value.widgets)?value.widgets.filter(validWidget):[],
    needs_snapshot:value.needs_snapshot===true,
    ...(object(history)?{history:{conversation_id:history.conversation_id as string,message_id:history.message_id as string}}:{})};
}
async function request(path:string,method:'POST'|'PATCH',body:unknown,csrf:string,signal?:AbortSignal){
  return requestChatJson('/api/coach/'+path,{method,headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
    cache:'no-store',credentials:'same-origin',body:JSON.stringify(body)},12_000,signal);
}
export async function requestCoachTurn(command:CoachCommand,csrf:string,signal?:AbortSignal){
  const result=await request('turns','POST',command,csrf,signal);
  if(result===null)return null;
  const decoded=decodeCoachReply(result);
  if(!decoded)throw new HistoryFailure(200,'unusable');
  return decoded;
}

type CoachReceipt={state:'UNKNOWN'}|{state:'CANCELLED'}|{state:'READY';question:string;result:CoachReply|null};
function decodeCoachReceipt(result:unknown):CoachReceipt{
  if(object(result)&&result.state==='UNKNOWN')return {state:'UNKNOWN'};
  if(object(result)&&result.state==='CANCELLED')return {state:'CANCELLED'};
  if(object(result)&&result.state==='READY'&&typeof result.question==='string'&&result.question.length<=2000){
    const reply=result.result===null?null:decodeCoachReply(result.result);
    if(result.result===null||reply)return {state:'READY',question:result.question,result:reply};
  }
  throw new HistoryFailure(200,'unusable');
}

export async function recoverCoachTurn(key:string,signal?:AbortSignal):Promise<CoachReceipt>{
  return decodeCoachReceipt(await requestChatJson('/api/coach/turns/status?'+new URLSearchParams({idempotency_key:key}),
    {method:'GET',cache:'no-store',credentials:'same-origin'},8000,signal));
}
export async function cancelCoachTurn(key:string,csrf:string):Promise<CoachReceipt>{
  return decodeCoachReceipt(await request('turns/cancel','POST',{idempotency_key:key},csrf));
}

export async function readCoachHistory(conversationId:string,owner:string,messageIds:string[]):Promise<Record<string,CoachReply>>{
  if(!messageIds.length)return {};
  const data=await requestChatJson('/api/coach/turns/history?'+new URLSearchParams({
    conversation_id:conversationId,message_ids:messageIds.join(',')
  }),{method:'GET',cache:'no-store',credentials:'same-origin'},8000);
  if(!object(data)||data.conversation_id!==conversationId||data.owner_user_id!==owner)
    throw new HistoryFailure(0,'invalid');
  if(!object(data.results))throw new HistoryFailure(200,'unusable');
  const results:Record<string,CoachReply>=Object.create(null);
  for(const [id,value] of Object.entries(data.results)){
    const reply=decodeCoachReply(value);
    if(!messageIds.includes(id)||!reply||reply.history?.conversation_id!==conversationId||reply.history?.message_id!==id)
      throw new HistoryFailure(200,'unusable');
    results[id]=reply;
  }
  return results;
}

export const QUICK_COACH_TOOLS=[
  {tool:'health',title:'تحلیل وضعیت مالی من',icon:Activity,tone:'text-emerald-700'},
  {tool:'actions',title:'برنامه اقدام این هفته',icon:CalendarCheck,tone:'text-blue-700'},
  {tool:'lesson',title:'درس ۵دقیقه‌ای برای شکاف من',icon:GraduationCap,tone:'text-amber-700'},
  {tool:'record',title:'ثبت درآمد یا پس‌انداز جدید',icon:Wallet,tone:'text-blue-700'},
] as const;
export function CoachQuickActions({onPick,disabled=false}:{onPick:(tool:CoachTool|'record',title:string)=>void;disabled?:boolean}){
  return <div className="mx-auto mb-2 flex max-w-[52rem] flex-wrap gap-1.5" aria-label="اقدام‌های سریع مربی">
    {QUICK_COACH_TOOLS.filter(item=>item.tool!=='lesson'||panelFlags.learning).map(({tool,title,icon:Glyph,tone})=><Button variant="outline" key={tool} className="min-h-11 rounded-full bg-white px-2.5 text-xs text-foreground"
      disabled={disabled} onClick={()=>onPick(tool,title)}><Glyph className={tone} aria-hidden="true" strokeWidth={1.85}/>{title}</Button>)}
  </div>;
}

export function coachLesson(hash:string){
  if(!panelFlags.learning||!hash.startsWith('#coach/'))return undefined;
  const parts=hash.split('/').slice(1);
  return (parts.length===1||parts.length===3)&&parts.every(part=>codes.test(part))?parts:undefined;
}

function money(value:string){return <><bdi dir="ltr">{fa.format(BigInt(value))}</bdi> تومان</>;}

function ActionChecklist({widget,csrf}:{widget:Checklist;csrf:string}){
  const [tasks,setTasks]=useState(widget.tasks);
  const [pending,setPending]=useState<string>();
  const [error,setError]=useState('');
  useEffect(()=>{
    function handle(event:Event){
      const update=(event as CustomEvent<TaskUpdate>).detail;
      setTasks(previous=>previous.map(task=>task.id===update.id?{...task,is_completed:update.is_completed}:task));
    }
    window.addEventListener('coach-task-changed',handle);
    return ()=>window.removeEventListener('coach-task-changed',handle);
  },[]);
  async function toggle(task:Task){
    if(pending)return;
    const publish=(update:TaskUpdate)=>window.dispatchEvent(new CustomEvent('coach-task-changed',{detail:update}));
    setPending(task.id);setError('');
    publish({id:task.id,is_completed:!task.is_completed,completed_at:!task.is_completed?new Date().toISOString():null});
    try{
      const data=await request('plan/tasks/'+task.id,'PATCH',{is_completed:!task.is_completed},csrf);
      if(!object(data)||!validTask(data.item)||data.item.id!==task.id)throw new Error('Invalid task');
      window.dispatchEvent(new Event('coach-context-updated'));
    }catch(cause){
      publish({id:task.id,is_completed:task.is_completed,completed_at:task.is_completed?new Date().toISOString():null});
      window.dispatchEvent(new Event('coach-context-updated'));
      setError(persianError(cause));
    }finally{setPending(undefined);}
  }
  return <>
    <h3 className="m-0 flex items-center gap-2 font-semibold"><CalendarCheck size={19} className="text-primary" aria-hidden="true"/> اقدام‌های هفته</h3>
    {tasks.length?<ul className="m-0 mt-2 grid list-none gap-2 p-0">{tasks.map(task=><li key={task.id}>
      <label className={cn('flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border border-border p-2 text-sm',task.is_completed&&'border-emerald-200 bg-emerald-50 text-emerald-800')}>
        <input type="checkbox" className="size-4 shrink-0 accent-emerald-700" checked={task.is_completed}
          disabled={Boolean(pending)} onChange={()=>void toggle(task)}/><span><BidiText text={task.title}/></span>
      </label>
    </li>)}</ul>:<p className="m-0 mt-2 text-sm text-muted">برای این هفته اقدامی ثبت نشده است.</p>}
    {error&&<p role="alert" className="text-red-700">{error}</p>}
  </>;
}

function MicroQuiz({widget}:{widget:Quiz}){
  const [selected,setSelected]=useState<number>();
  const attribution=widget.source?.direct_author==='کمیل رودی'?'تألیف مستقیم دکتر کمیل رودی':
    widget.source?.editorial_supervision?'زیر نظر سردبیری '+widget.source.editorial_supervision:null;
  return <>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="m-0 font-semibold">{widget.title}</h3>
      <Badge variant="reference" className="rounded-full">{attribution?'منبع: '+attribution:'تمرین دوره'}</Badge>
    </div>
    <p className="my-2 text-sm"><BidiText text={widget.tip}/></p>
    {widget.source&&<p className="my-1 text-xs text-muted">{widget.source.title} · {widget.source.locator}</p>}
    <p className="my-2 font-medium">{widget.question}</p>
    <div className="grid gap-1.5">{widget.options.map((option,index)=><Button variant="outline" key={index}
      aria-pressed={selected===index} onClick={()=>setSelected(index)}
      className={cn('justify-start whitespace-normal text-start',selected!==undefined&&index===widget.correct&&'border-emerald-400 bg-emerald-50 text-emerald-800',
        selected===index&&index!==widget.correct&&'border-red-300 bg-red-50 text-red-800')}>
      {selected===index&&(index===widget.correct?<Check aria-hidden="true"/>:<X aria-hidden="true"/>)}{option}
    </Button>)}</div>
    {selected!==undefined&&<p role="status" className={cn('my-2 text-sm',selected===widget.correct?'text-emerald-800':'text-red-800')}>
      <strong>{selected===widget.correct?'درست است. ':'این گزینه درست نیست. '}</strong>{widget.explanation}
    </p>}
    {panelFlags.learning&&<Button asChild variant="outline" className="mt-2"><a href={academyHref(...widget.lesson)}>باز کردن درس کامل</a></Button>}
  </>;
}

export function CoachWidgets({widgets,csrf,onNavigate,onClarify}:{widgets:Widget[];csrf:string;onClarify?:(reply:string)=>void;onNavigate:(tab:'profile'|'actions')=>void}){
  if(!widgets.length)return null;
  return <div className="mt-3 grid gap-2.5">{widgets.map((widget,index)=><Card key={widget.kind+index}
    data-widget={widget.kind} className={cn('rounded-2xl p-3 sm:p-4',widget.kind==='micro_quiz'&&'border-amber-200 bg-amber-50/35')}>
    {widget.kind==='financial_health'?<>
      <h3 className="m-0 flex items-center gap-2 font-semibold"><Activity size={19} className="text-emerald-700" aria-hidden="true"/> سلامت مالی <Badge variant="success" className="ms-auto"><bdi dir="ltr">{fa.format(widget.score)}</bdi> از ۱۰۰</Badge></h3>
      <Progress className="my-2" value={widget.score} aria-label="امتیاز سلامت مالی"/>
      <dl className="my-2 grid gap-2 text-sm sm:grid-cols-3">
        <div><dt className="text-muted">مازاد ماهانه</dt><dd className="m-0 font-semibold">{money(widget.monthly_surplus_toman)}</dd></div>
        <div><dt className="text-muted">نسبت قسط به درآمد</dt><dd className="m-0 font-semibold"><bdi dir="ltr">{widget.dti===null?'—':fa.format(widget.dti*100)+'٪'}</bdi></dd></div>
        <div><dt className="text-muted">پوشش اضطراری</dt><dd className="m-0 font-semibold"><bdi dir="ltr">{widget.emergency_coverage_months===null?'—':fa.format(widget.emergency_coverage_months)}</bdi> ماه</dd></div>
      </dl>
      <div className="flex flex-wrap gap-2"><Button variant="outline" onClick={()=>onNavigate('profile')}>ویرایش در داشبورد</Button>
        <Button variant="outline" onClick={()=>onNavigate('actions')}>برنامه اقدام</Button></div>
    </>:widget.kind==='action_checklist'?<ActionChecklist widget={widget} csrf={csrf}/>:
      widget.kind==='micro_quiz'?<MicroQuiz widget={widget}/>:widget.kind==='clarification'?
      <div className="flex flex-wrap gap-2">{widget.options.map(option=><Button key={option} type="button" variant="outline"
        className="min-h-11 h-auto max-w-full whitespace-normal text-start" disabled={!onClarify} onClick={()=>onClarify?.(option)}>{option}</Button>)}</div>:
      <>
        <h3 className="m-0 flex items-center gap-2 font-semibold"><Check size={18} className="text-emerald-700" aria-hidden="true"/> {widget.label??eventLabels[widget.event_type]}</h3>
        <dl className="my-2 grid gap-2 text-sm sm:grid-cols-2">
          <div><dt className="text-muted">مقدار قبلی</dt><dd className="m-0">{money(widget.previous_toman)}</dd></div>
          <div><dt className="text-muted">مقدار جدید</dt><dd className="m-0 font-semibold">{money(widget.new_toman)}</dd></div>
        </dl>
        {widget.score_before!==null&&widget.score_after!==null&&<Badge variant={widget.score_change!==null&&widget.score_change>=0?'success':'reference'}>
          امتیاز سلامت <bdi dir="ltr">{fa.format(widget.score_before)} → {fa.format(widget.score_after)}</bdi>
          {widget.score_change!==null&&<> · <bdi dir="ltr">{fa.format(widget.score_change)}</bdi> تغییر</>}
        </Badge>}
      </>}
  </Card>)}</div>;
}

const fields=[
  ['monthly_income','درآمد ماهانه'],
  ['monthly_expenses','هزینه‌های ضروری زندگی ماهانه'],
  ['monthly_installments','مجموع اقساط و بدهی ماهانه'],
  ['emergency_fund','پس‌انداز اضطراری فعلی'],
] as const;
const concerns=[['debt','فشار اقساط'],['reserve','نداشتن صندوق اضطراری'],['inflation','سرمایه‌گذاری در تورم']] as const;

export function OnboardingWizard({csrf,auto,onComplete,dialogRef,conversationId}:{
  csrf:string;auto:boolean;onComplete:(reply:CoachReply)=>void;dialogRef:React.RefObject<HTMLDialogElement|null>;conversationId?:string|null;
}){
  const opened=useRef(false);
  const key=useRef('');
  const [step,setStep]=useState(0);
  const [concern,setConcern]=useState('');
  const [values,setValues]=useState<string[]>(['','','','0']);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  useEffect(()=>{
    if(auto&&!opened.current&&dialogRef.current){
      opened.current=true;
      dialogRef.current.showModal();
    }
  },[auto,dialogRef]);
  const index=step-1;
  const amount=(position:number)=>amountInToman(values[position].trim()||(position===3?'0':''),'toman');
  const ready=step===0?Boolean(concern):amount(index)!==null;
  async function advance(){
    if(!ready||busy)return;
    if(step<4){setStep(step+1);return;}
    setError('');setBusy(true);
    try{
      const profile=Object.fromEntries(fields.map(([field],position)=>[field,amount(position)!.toString()]));
      const result=await requestCoachTurn({question:'سنجش سریع ۹۰ثانیه‌ای',idempotency_key:key.current||=crypto.randomUUID(),
        tool:'onboarding',concern,profile:{...profile,currency_input_unit:'toman'},conversation_id:conversationId},csrf);
      if(!result)throw new Error('Missing onboarding response');
      dialogRef.current?.close();setStep(0);setConcern('');setValues(['','','','0']);key.current='';
      window.dispatchEvent(new Event('coach-context-updated'));
      onComplete(result);
    }catch(cause){setError(cause instanceof HistoryFailure?failureLabel(cause):persianError(cause));}
    finally{setBusy(false);}
  }
  return <UnifiedModal ref={dialogRef} title="سنجش سریع ۹۰ثانیه‌ای">
    <div className="grid gap-3">
      <div className="flex items-center justify-between gap-2 text-sm text-muted">
        <Sparkles className="text-primary" aria-hidden="true"/> <span>مرحلهٔ {fa.format(step+1)} از ۵</span>
      </div>
      <Progress value={step+1} max={5} aria-label="پیشرفت سنجش سریع"/>
      {step===0?<><h3 className="my-1 font-semibold">دغدغهٔ اصلی مالی شما چیست؟</h3>
        {concerns.map(([value,label])=><Button variant={concern===value?'default':'outline'} key={value}
          aria-pressed={concern===value} onClick={()=>{setConcern(value);key.current='';}}>{label}</Button>)}
      </>:<CurrencyInput spellOut key={step} label={fields[index][1]+' به تومان'} value={values[index]} onChange={value=>{
        setValues(previous=>previous.map((item,position)=>index===position?value:item));key.current='';
      }}/>}
      {step===4&&<p className="text-sm text-muted">اگر صندوق اضطراری ندارید، صفر وارد کنید. مقدار خالی نیز صفر ثبت می‌شود.</p>}
      {error&&<p role="alert" className="m-0 text-red-700">{error}</p>}
    </div>
    <ModalActions>
      {step>0&&<Button variant="outline" onClick={()=>setStep(step-1)} disabled={busy}>قبلی</Button>}
      <Button className="min-h-11! whitespace-normal" onClick={()=>void advance()} disabled={!ready||busy}>{step<4?'ادامه':busy?'در حال ثبت…':'ثبت و مشاهدهٔ نتیجه'}</Button>
    </ModalActions>
  </UnifiedModal>;
}
