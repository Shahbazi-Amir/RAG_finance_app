'use client';

import {useEffect,useRef,useState} from 'react';
import {ClipboardList,MessageCircle,Clock} from 'lucide-react';
import {Button} from '../components/ui/button';
import {Badge} from '../components/ui/badge';
import {Card,CardContent,CardHeader,CardTitle} from '../components/ui/card';
import {assessmentHubApi,type AssessmentHubPage,type HubPack,type HubStatus,type ChatAssessmentState} from '../history/client';
import {persianError} from './persian-errors';

const statusLabels:Record<HubStatus,string>={draft:'در حال تکمیل',submitted:'تکمیل‌شده',not_started:'شروع نشده'};
const selectClass='min-h-11 w-full rounded-lg border border-border bg-surface px-3 text-sm focus-visible:outline-2 focus-visible:outline-primary';
const pageSize=20;
export const isHubPack=(item:HubPack)=>item.pack_code!=='memar_ladder_5';

export function AssessmentHubCard({item,recommended,onOpen,onChat}:{
  item:HubPack;recommended:boolean;onOpen:()=>void;onChat?:()=>void;
}){
  return <Card asChild><article className="flex flex-col gap-3 p-4">
    <div className="flex flex-wrap gap-2">
      <Badge variant={item.completion_status==='submitted'?'success':'outline'}>{statusLabels[item.completion_status]}</Badge>
      {recommended&&<Badge variant="reference">پیشنهاد مرحلهٔ بعد</Badge>}
    </div>
    <CardTitle className="break-words">{item.title}</CardTitle>
    {item.description&&<p className="text-sm text-muted break-words">{item.description}</p>}
    <div className="flex flex-wrap gap-2 text-sm text-muted">
      <span>{item.category}</span><span>سطح {item.level.toLocaleString('fa-IR')}</span>
      <span className="inline-flex items-center gap-1"><Clock size={16}/>{item.estimated_minutes.toLocaleString('fa-IR')} دقیقه</span>
      <span>{item.question_count.toLocaleString('fa-IR')} سؤال</span>
    </div>
    <div className="mt-auto flex flex-wrap gap-2">
      <Button variant="outline" onClick={onOpen}>{item.completion_status==='submitted'?'مشاهدهٔ نتیجه':item.completion_status==='draft'?'ادامهٔ آزمون':'شروع آزمون'}</Button>
      {onChat&&item.completion_status!=='submitted'&&<Button onClick={onChat}><MessageCircle/>{item.completion_status==='draft'?'ادامه در چت':'شروع در چت'}</Button>}
    </div>
  </article></Card>;
}

export function AssessmentHubPanel({onOpen,onChat}:{onOpen:(pack:string)=>void;onChat?:(pack:string)=>void}){
  const [category,setCategory]=useState('');
  const [status,setStatus]=useState<HubStatus|''>('');
  const [offset,setOffset]=useState(0);
  const [page,setPage]=useState<AssessmentHubPage|null>(null);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState('');
  const [refresh,setRefresh]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    setLoading(true);setError('');
    void assessmentHubApi.list({category:category||undefined,status:status||undefined,limit:pageSize,offset},controller.signal)
      .then(result=>{if(!controller.signal.aborted)setPage(result);})
      .catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[category,status,offset,refresh]);
  const items=page?.items.filter(isHubPack)??[];
  const recommendation=page?.recommended_pack==='memar_ladder_5'
    ?items.find(item=>item.completion_status!=='submitted')?.pack_code:page?.recommended_pack;
  return <section dir="rtl" className="grid gap-3" aria-label="هاب آزمون‌ها">
    <div className="grid gap-2 sm:grid-cols-2">
      <label className="grid gap-1">دستهٔ آزمون<select className={selectClass} value={category} onChange={event=>{setCategory(event.target.value);setOffset(0);}}>
        <option value="">همهٔ دسته‌ها</option>{page?.categories.map(value=><option key={value} value={value}>{value}</option>)}
      </select></label>
      <label className="grid gap-1">وضعیت<select className={selectClass} value={status} onChange={event=>{setStatus(event.target.value as HubStatus|'');setOffset(0);}}>
        <option value="">همهٔ وضعیت‌ها</option>{Object.entries(statusLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}
      </select></label>
    </div>
    {loading?<p role="status">در حال بارگیری آزمون‌ها…</p>:error?<div role="alert" className="grid gap-2"><p>{error}</p>
      <Button variant="outline" onClick={()=>setRefresh(value=>value+1)}>تلاش مجدد</Button></div>:<>
      {!items.length&&<p>آزمونی با این فیلتر یافت نشد.</p>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{items.map(item=><AssessmentHubCard key={item.pack_code}
        item={item} recommended={item.pack_code===recommendation} onOpen={()=>onOpen(item.pack_code)}
        onChat={onChat?()=>onChat(item.pack_code):undefined}/>)}</div>
      <nav aria-label="صفحه‌بندی آزمون‌ها" className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="outline" disabled={!offset} onClick={()=>setOffset(value=>Math.max(0,value-pageSize))}>صفحهٔ قبل</Button>
        <span>صفحهٔ {(offset/pageSize+1).toLocaleString('fa-IR')}</span>
        <Button variant="outline" disabled={offset+pageSize>=(page?.total??0)} onClick={()=>setOffset(value=>value+pageSize)}>صفحهٔ بعد</Button>
      </nav>
    </>}
  </section>;
}

export function ChatAssessmentCard({csrf,requestedPack,onOpen,onComplete}:{
  csrf:string;requestedPack?:string;onOpen:(pack:string)=>void;onComplete:()=>void;
}){
  const [state,setState]=useState<ChatAssessmentState|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const started=useRef<string|undefined>(undefined);
  const card=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    // A selected pack arrives only after the user explicitly chose the chat action.
    if(requestedPack&&started.current!==requestedPack){
      started.current=requestedPack;
      void begin(requestedPack);
      card.current?.scrollIntoView({block:'nearest'});
    }
  },[requestedPack]);
  // Starting is a write; the explicit action chooses the pack and resumes the shared attempt.
  async function begin(pack?:string){
    setBusy(true);setError('');
    try{
      if(!pack){
        const page=await assessmentHubApi.list({limit:20});
        pack=page.recommended_pack&&page.recommended_pack!=='memar_ladder_5'?page.recommended_pack:
          page.items.filter(isHubPack).find(item=>item.completion_status!=='submitted')?.pack_code;
      }
      if(!pack){setError('آزمون ناتمامی برای پیشنهاد وجود ندارد.');return;}
      const next=await assessmentHubApi.start(csrf,pack);
      setState(next);
      if(next.status==='submitted')onComplete();
    }catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  async function answer(value:string){
    if(!state||busy)return;
    setBusy(true);setError('');
    try{
      const next=await assessmentHubApi.answer(csrf,state,value);
      setState(next);
      if(next.status==='submitted')onComplete();
    }catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  return <div ref={card}><Card dir="rtl" className="my-3">
    <CardHeader><CardTitle className="flex items-center gap-2"><ClipboardList size={18}/>آزمون در چت</CardTitle></CardHeader>
    <CardContent className="grid gap-3">
      {!state?<Button disabled={busy} onClick={()=>void begin(requestedPack)}>{requestedPack?'شروع یا ادامهٔ آزمون انتخاب‌شده':'شروع یا ادامهٔ آزمون پیشنهادی'}</Button>:
        state.status==='submitted'?<p role="status">آزمون تکمیل شد و نتیجه در بخش آزمون‌ها ثبت شد.</p>:
          state.next_question&&<>
            <p className="font-semibold break-words">{state.next_question.text}</p>
            <div className="flex flex-wrap gap-2" role="group" aria-label="گزینه‌های سؤال">
              {Object.entries(state.next_question.choices??{}).map(([value,label])=><Button variant="outline" disabled={busy} key={value} onClick={()=>void answer(value)}>{label}</Button>)}
            </div>
          </>}
      {state&&<Button variant="outline" disabled={busy} onClick={()=>onOpen(state.pack_code)}>{state.status==='submitted'?'مشاهدهٔ نتیجه در آزمون‌ها':'ادامه در بخش آزمون‌ها'}</Button>}
      {error&&<div role="alert" className="grid gap-2"><p>{error}</p>{state&&<Button variant="outline" disabled={busy} onClick={()=>void begin(state.pack_code)}>بارگیری آخرین وضعیت آزمون</Button>}</div>}
    </CardContent>
  </Card></div>;
}
