'use client';

import {panelStyles} from './panel-slots';

import {useEffect,useRef,useState,type FormEvent} from 'react';
import {FilePlus,PenLine,RefreshCw,Sparkles} from 'lucide-react';
import {Button} from '../components/ui/button';
import {Badge} from '../components/ui/badge';
import {Card,CardContent,CardHeader,CardTitle} from '../components/ui/card';
import {Input} from '../components/ui/input';
import {Textarea} from '../components/ui/textarea';
import {Tabs,TabsContent,TabsList,TabsTrigger} from '../components/ui/tabs';
import {UnifiedModal} from './unified-modal';
import {persianError} from './persian-errors';
import {enrichmentApi,enrichmentCreditLabels,enrichmentGateByStatus,type EnrichmentDraft,type EnrichmentFields,
  type EnrichmentGate,type EnrichmentKind,type EnrichmentQueueItem,type EnrichmentStatus} from '../history/client';

const kinds:Record<EnrichmentKind,string>={approved_answer:'پاسخ تأییدشده',new_source:'منبع جدید'};
const statuses:Record<EnrichmentStatus,string>={
  draft:'پیش‌نویس · قرنطینه',reviewed:'بازبینی‌شده · قرنطینه',approved:'تأیید علمی · قرنطینه',published:'منتشرشده',
};
const gates:Record<EnrichmentGate,string>={review:'بازبینی',approve:'تأیید علمی',publish:'انتشار',rollback:'بازگشت از انتشار'};
const queueStatuses={pending:'در صف',handled:'رسیدگی‌شده',dismissed:'کنار گذاشته‌شده'} as const;

type Editor={id?:string;queue_id?:string;kind:EnrichmentKind;fields:EnrichmentFields};
function newEditor(kind:EnrichmentKind,queue?:EnrichmentQueueItem):Editor{
  return {kind,queue_id:queue?.id,fields:{question:queue?.question??'',content:'',source_title:'',credit_role:'direct_author'}};
}

export function EnrichmentDraftCard({item,busy,onEdit,onGate}:{
  item:EnrichmentDraft;busy:boolean;onEdit:()=>void;onGate:(operation:EnrichmentGate)=>void;
}){
  const gate=enrichmentGateByStatus[item.status];
  return <Card>
    <CardHeader><CardTitle className="min-w-0 wrap-anywhere">{item.question}</CardTitle></CardHeader>
    <CardContent className={panelStyles.cardContent}>
      <div className={panelStyles.actions}>
        <Badge variant={item.status==='published'?'success':'reference'}>{statuses[item.status]}</Badge>
        <Badge variant="outline">{kinds[item.kind]}</Badge>
      </div>
      <p className="min-w-0 whitespace-pre-wrap wrap-anywhere">{item.content}</p>
      <p className="text-sm text-muted break-words">{item.source_title} · {enrichmentCreditLabels[item.credit_role]}</p>
      <div className={panelStyles.actions}>
        {item.status==='draft'&&<Button variant="outline" disabled={busy} aria-label={'ویرایش '+item.question}
          onClick={onEdit}><PenLine/>ویرایش</Button>}
        <Button disabled={busy} variant={item.status==='published'?'outline':'default'}
          onClick={()=>onGate(gate)}>{gates[gate]}</Button>
      </div>
    </CardContent>
  </Card>;
}

export function EnrichmentPanel({csrf}:{csrf:string}){
  const [queue,setQueue]=useState<EnrichmentQueueItem[]>([]);
  const [drafts,setDrafts]=useState<EnrichmentDraft[]>([]);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [editor,setEditor]=useState<Editor>(newEditor('approved_answer'));
  const [editorError,setEditorError]=useState('');
  const [editorNotice,setEditorNotice]=useState('');
  const dialog=useRef<HTMLDialogElement>(null);

  async function load(signal?:AbortSignal){
    const [questions,items]=await Promise.all([enrichmentApi.queue(signal),enrichmentApi.drafts(signal)]);
    if(!signal?.aborted){setQueue(questions);setDrafts(items);}
  }
  useEffect(()=>{
    const controller=new AbortController();
    void load(controller.signal).catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);

  function open(value:Editor){
    setEditor(value);setEditorError('');setEditorNotice('');
    dialog.current?.showModal();
  }
  async function run(action:()=>Promise<unknown>,message:string){
    setBusy(true);setError('');setNotice('');
    try{await action();await load();setNotice(message);}
    catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  function field<K extends keyof EnrichmentFields>(key:K,value:EnrichmentFields[K]){
    setEditor(old=>({...old,fields:{...old.fields,[key]:value}}));
  }
  async function generate(){
    setBusy(true);setEditorError('');setEditorNotice('');
    try{
      const result=await enrichmentApi.generate(csrf,editor.fields.question.trim());
      if(result.mode==='generated'){field('content',result.content);setEditorNotice('پیش‌نویس تولید شد. متن را بررسی کنید و سپس ذخیره کنید.');}
      else setEditorNotice('مدل دوم در دسترس نیست یا تنظیم نشده است. می‌توانید متن را دستی وارد کنید.');
    }catch(cause){setEditorError(persianError(cause));}
    finally{setBusy(false);}
  }
  async function save(event:FormEvent){
    event.preventDefault();setBusy(true);setEditorError('');setEditorNotice('');
    try{
      const fields=editor.fields;
      if(editor.id)await enrichmentApi.edit(csrf,editor.id,fields);
      else await enrichmentApi.create(csrf,{...fields,kind:editor.kind,...(editor.queue_id?{queue_id:editor.queue_id}:{})});
      dialog.current?.close();setNotice('پیش‌نویس در قرنطینه ذخیره شد.');
      await load();
    }catch(cause){
      if(dialog.current?.open)setEditorError(persianError(cause));
      else setError(persianError(cause));
    }finally{setBusy(false);}
  }

  return <div dir="rtl" className={panelStyles.root}>
    <div className={panelStyles.header}>
      <h2 className={panelStyles.title}>غنی‌سازی دانش</h2>
      <Button variant="outline" disabled={busy||loading} onClick={()=>void run(()=>Promise.resolve(),'فهرست به‌روز شد.')}>
        <RefreshCw/>به‌روزرسانی
      </Button>
    </div>
    {error&&<p role="alert" className="text-sm text-red-700">{error}</p>}
    {notice&&<p role="status" className="text-sm text-progress">{notice}</p>}
    {loading?<p role="status">در حال بارگیری…</p>:<Tabs defaultValue="queue" dir="rtl">
      <TabsList className="flex h-auto w-full max-w-full flex-wrap justify-start">
        <TabsTrigger value="queue">صف سؤالات بی‌پاسخ</TabsTrigger>
        <TabsTrigger value="drafts">پیش‌نویس‌ها</TabsTrigger>
      </TabsList>
      <TabsContent value="queue" className={panelStyles.cardContent}>
        {!queue.length&&<p>سؤالی در صف ثبت نشده است.</p>}
        {queue.map(item=><Card key={item.id}>
          <CardHeader><CardTitle className="min-w-0 wrap-anywhere">{item.question}</CardTitle></CardHeader>
          <CardContent className={panelStyles.cardContent}>
            <div className={panelStyles.actions}><Badge variant="outline">{queueStatuses[item.status]}</Badge>
              <Badge variant="outline">{item.occurrences.toLocaleString('fa-IR')} بار بی‌پاسخ</Badge></div>
            <div className={panelStyles.actions}>
              <Button disabled={busy} onClick={()=>open(newEditor('approved_answer',item))}><FilePlus/>تبدیل به پیش‌نویس</Button>
              {item.status!=='handled'&&<Button variant="outline" disabled={busy} onClick={()=>void run(()=>enrichmentApi.setQueueStatus(csrf,item.id,'handled'),'وضعیت صف ذخیره شد.')}>رسیدگی شد</Button>}
              {item.status!=='dismissed'&&<Button variant="outline" disabled={busy} onClick={()=>void run(()=>enrichmentApi.setQueueStatus(csrf,item.id,'dismissed'),'وضعیت صف ذخیره شد.')}>کنار گذاشتن</Button>}
              {item.status!=='pending'&&<Button variant="outline" disabled={busy} onClick={()=>void run(()=>enrichmentApi.setQueueStatus(csrf,item.id,'pending'),'سؤال به صف برگشت.')}>بازگشت به صف</Button>}
            </div>
          </CardContent>
        </Card>)}
      </TabsContent>
      <TabsContent value="drafts" className={panelStyles.cardContent}>
        <div className={panelStyles.actions}>
          <Button disabled={busy} onClick={()=>open(newEditor('approved_answer'))}><FilePlus/>پیش‌نویس پاسخ</Button>
          <Button variant="outline" disabled={busy} onClick={()=>open(newEditor('new_source'))}><FilePlus/>پیش‌نویس منبع جدید</Button>
        </div>
        {!drafts.length&&<p>پیش‌نویسی ثبت نشده است.</p>}
        {drafts.map(item=><EnrichmentDraftCard key={item.id} item={item} busy={busy}
          onEdit={()=>open({id:item.id,kind:item.kind,fields:{question:item.question,content:item.content,source_title:item.source_title,credit_role:item.credit_role}})}
          onGate={operation=>void run(()=>enrichmentApi.gate(csrf,item.id,operation),'وضعیت پیش‌نویس به‌روز شد.')}/>)}
      </TabsContent>
    </Tabs>}
    <UnifiedModal ref={dialog} title={editor.id?'ویرایش پیش‌نویس':'ساخت پیش‌نویس'}>
      <form className="grid gap-4" onSubmit={save}>
        {!editor.id&&<div role="group" aria-label="مسیر غنی‌سازی" className={panelStyles.actions}>
          {Object.entries(kinds).map(([kind,label])=><Button key={kind} disabled={busy} variant={editor.kind===kind?'default':'outline'}
            aria-pressed={editor.kind===kind} onClick={()=>setEditor(old=>({...old,kind:kind as EnrichmentKind}))}>{label}</Button>)}
        </div>}
        <label className="grid gap-1">پرسش عمومی<Input required maxLength={2000} value={editor.fields.question} disabled={busy} onChange={event=>field('question',event.target.value)}/></label>
        <Button variant="outline" disabled={busy||!editor.fields.question.trim()} onClick={()=>void generate()}><Sparkles/>تولید پیش‌نویس با مدل دوم</Button>
        <label className="grid gap-1">{editor.kind==='approved_answer'?'متن پاسخ':'متن منبع جدید'}
          <Textarea required maxLength={50000} rows={6} value={editor.fields.content} disabled={busy} onChange={event=>field('content',event.target.value)}/></label>
        <label className="grid gap-1">عنوان منبع<Input required maxLength={500} value={editor.fields.source_title} disabled={busy} onChange={event=>field('source_title',event.target.value)}/></label>
        <div role="group" aria-label="نقش اعتبار منبع" className="grid gap-2">
          <span>نقش اعتبار منبع</span>
          <div className={panelStyles.actions}>{Object.entries(enrichmentCreditLabels).map(([credit,label])=><Button key={credit}
            disabled={busy} variant={editor.fields.credit_role===credit?'default':'outline'} aria-pressed={editor.fields.credit_role===credit}
            onClick={()=>field('credit_role',credit as EnrichmentFields['credit_role'])}>{label}</Button>)}</div>
        </div>
        {editorError&&<p role="alert" className="text-red-700">{editorError}</p>}
        {editorNotice&&<p role="status">{editorNotice}</p>}
        <Button type="submit" disabled={busy}>ذخیره در قرنطینه</Button>
      </form>
    </UnifiedModal>
  </div>;
}
