'use client';

import {panelStyles} from './panel-slots';

import {useEffect,useId,useRef,useState,type FormEvent,type ReactNode} from 'react';
import {FileUp,MessageSquareText,Pencil,Plus,Trash2,Wallet} from 'lucide-react';
import {HistoryFailure,ledgerApi,selectableLedgerRows,type LedgerFields,type LedgerFilters,type LedgerImport,
  type LedgerItem,type LedgerMonth,type LedgerPreview,type LedgerRow} from '../history/client';
import {Badge} from '../components/ui/badge';
import {Button} from '../components/ui/button';
import {Card,CardContent,CardHeader,CardTitle} from '../components/ui/card';
import {Input} from '../components/ui/input';
import {Textarea} from '../components/ui/textarea';
import {Tabs,TabsContent,TabsList,TabsTrigger} from '../components/ui/tabs';
import {CurrencyInput} from './money-field';
import {ModalActions,UnifiedModal} from './unified-modal';

const directions={income:'درآمد',expense:'هزینه'} as const;
const sources={manual:'دستی',tabular_import:'صورت‌حساب',sms_paste:'پیامک بانکی'} as const;
const number=new Intl.NumberFormat('fa-IR');
const dates=new Intl.DateTimeFormat('fa-IR',{dateStyle:'short',timeStyle:'short',timeZone:'Asia/Tehran'});
const timeParts=new Intl.DateTimeFormat('en-CA',{
  timeZone:'Asia/Tehran',year:'numeric',month:'2-digit',day:'2-digit',
  hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23',
});
const fieldClass=panelStyles.select;
const pageSize=25;

function localTime(date:Date){
  const parts=Object.fromEntries(timeParts.formatToParts(date).map(({type,value})=>[type,value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}:${parts.second}`;
}

function money(value:number|string){
  const formatted=typeof value==='string'?number.format(BigInt(value)):number.format(value);
  return <><bdi dir="ltr" className="tabular-nums">{formatted}</bdi> <span className="text-xs">تومان</span></>;
}

function errorMessage(cause:unknown){
  switch(cause instanceof HistoryFailure?cause.status:0){
    case 401: case 403: return 'نشست شما معتبر نیست. دوباره وارد حساب شوید.';
    case 404: return 'تراکنش پیدا نشد یا قبلاً حذف شده است.';
    case 409: return 'تراکنش تکراری است یا پیش‌نمایش تغییر کرده است. فهرست یا پیش‌نمایش را دوباره بارگیری کنید.';
    case 413: return 'حجم ورودی بیش از حد مجاز است. فایل یا متن را به چند بخش تقسیم کنید.';
    case 415: return 'قالب فایل پشتیبانی نمی‌شود. فایل CSV یا XLSX را انتخاب کنید.';
    case 422: return 'ورودی قابل پردازش نیست. فیلدها، تاریخ و قالب ورودی را بررسی کنید.';
    default: return 'ارتباط با دفتر تراکنش‌ها برقرار نشد. دوباره تلاش کنید.';
  }
}

function Table({headings,children}:{headings:string[];children:ReactNode}){
  return <div className="min-w-0 w-full max-w-full overflow-x-auto" tabIndex={0} role="region" aria-label="جدول تراکنش‌ها">
    <table className="w-full border-collapse text-start text-sm">
      <thead><tr className="border-b border-border bg-canvas">
        {headings.map(heading=><th key={heading} scope="col" className="px-3 py-2 text-start">{heading}</th>)}
      </tr></thead>
      <tbody className="[&_td]:px-3 [&_td]:py-2 [&_tr]:border-b [&_tr]:border-border">{children}</tbody>
    </table>
  </div>;
}

function Pager({page,previous,next,hasNext,label}:{page:number;previous:()=>void;next:()=>void;hasNext:boolean;label:string}){
  return <nav aria-label={label} className="flex flex-wrap items-center gap-2">
    <Button type="button" className="min-h-11" variant="outline" disabled={!page} onClick={previous}>قبلی</Button>
    <span className="text-sm">صفحهٔ {number.format(page+1)}</span>
    <Button type="button" className="min-h-11" variant="outline" disabled={!hasNext} onClick={next}>بعدی</Button>
  </nav>;
}

function TransactionEditor({csrf,onChange,dialog,edit,remove}:{
  csrf:string;onChange:(message:string)=>void;dialog:React.RefObject<HTMLDialogElement|null>;edit?:LedgerItem;remove:boolean;
}){
  const formId=useId();
  const [values,setValues]=useState<LedgerFields>(()=>edit?{
    direction:edit.direction,amount_toman:edit.amount_toman,category:edit.category,
    occurred_at:localTime(new Date(edit.occurred_at)),description:edit.description,account:edit.account,
  }:{direction:'expense',amount_toman:'',category:'',occurred_at:localTime(new Date()),description:'',account:null});
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  function set<K extends keyof LedgerFields>(key:K,value:LedgerFields[K]){
    setValues(fields=>({...fields,[key]:value}));
  }
  async function submit(event:FormEvent){
    event.preventDefault();
    if(busy)return;
    setBusy(true);setError('');
    try{
      if(remove&&edit)await ledgerApi.remove(csrf,edit.id);
      else {
        const originalTime=edit?localTime(new Date(edit.occurred_at)):undefined;
        await ledgerApi.save(csrf,{
          ...values,occurred_at:edit&&values.occurred_at===originalTime?edit.occurred_at:values.occurred_at,
        },edit?.id);
      }
      dialog.current?.close();
      onChange(remove?'تراکنش حذف شد.':'تراکنش ذخیره شد.');
    }catch(cause){setError(errorMessage(cause));}
    finally{setBusy(false);}
  }
  return <form id={formId} onSubmit={submit} className="grid gap-3">
    {remove?<p>تراکنش {edit&&money(edit.amount_toman)} حذف شود؟</p>:<>
      <label className="grid gap-1 text-sm">جهت تراکنش
        <select className={fieldClass} value={values.direction} onChange={event=>set('direction',event.target.value==='income'?'income':'expense')}>
          <option value="expense">هزینه</option><option value="income">درآمد</option>
        </select>
      </label>
      <CurrencyInput label="مبلغ به تومان" value={String(values.amount_toman)} required onChange={value=>set('amount_toman',value)}/>
      <label className="grid gap-1 text-sm">تاریخ و زمان تهران
        <Input dir="ltr" className="min-h-11 min-w-0" type="datetime-local" step="1" required
          value={values.occurred_at} onChange={event=>set('occurred_at',event.target.value)}/>
      </label>
      <label className="grid gap-1 text-sm">دسته
        <Input className="min-h-11" maxLength={100} value={values.category} onChange={event=>set('category',event.target.value)}/>
      </label>
      <label className="grid gap-1 text-sm">شرح کوتاه
        <Input className="min-h-11" maxLength={250} value={values.description} onChange={event=>set('description',event.target.value)}/>
      </label>
      <label className="grid gap-1 text-sm">حساب یا کارت (اختیاری)
        <Input className="min-h-11" maxLength={120} value={values.account??''} onChange={event=>set('account',event.target.value||null)}/>
      </label>
    </>}
    {error&&<p role="alert" className="text-sm text-red-700">{error}</p>}
    <ModalActions>
      <Button type="button" className="min-h-11" variant="outline" onClick={()=>dialog.current?.close()}>انصراف</Button>
      <Button type="submit" className={remove?'min-h-11 bg-red-700 text-white hover:bg-red-800':'min-h-11'} form={formId} disabled={busy}>
        {busy?'در حال ثبت…':remove?'حذف تراکنش':'ذخیرهٔ تراکنش'}
      </Button>
    </ModalActions>
  </form>;
}

function LedgerList({csrf,revision,onChange}:{csrf:string;revision:number;onChange:(message:string)=>void}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [editor,setEditor]=useState<{key:number;item?:LedgerItem;remove:boolean}>();
  const [filters,setFilters]=useState<LedgerFilters>({});
  const [category,setCategory]=useState('');
  const [page,setPage]=useState(0);
  const [items,setItems]=useState<LedgerItem[]>();
  const [error,setError]=useState('');
  const [retry,setRetry]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    setItems(undefined);setError('');
    void ledgerApi.list({...filters,limit:pageSize+1,offset:page*pageSize},controller.signal)
      .then(data=>{
        if(controller.signal.aborted)return;
        if(!data.items.length&&page>0)setPage(value=>Math.max(0,value-1));
        else setItems(data.items);
      }).catch(cause=>{if(!controller.signal.aborted)setError(errorMessage(cause));});
    return ()=>controller.abort();
  },[filters,page,revision,retry]);
  useEffect(()=>{if(editor)dialog.current?.showModal();},[editor]);

  function open(item?:LedgerItem,remove=false){
    setEditor(previous=>({key:(previous?.key??0)+1,item,remove}));
  }
  return <div className={panelStyles.cardContent}>
    <Button className="min-h-11 justify-self-start" onClick={()=>open()}><Plus strokeWidth={1.85} aria-hidden="true"/> ثبت دستی</Button>
    <form className="grid items-end gap-2 sm:grid-cols-2 lg:grid-cols-4" onSubmit={event=>{
      event.preventDefault();
      const data=new FormData(event.currentTarget);
      setFilters({category:category.trim()||undefined,
        direction:(data.get('direction')||undefined) as LedgerFilters['direction'],
        source:(data.get('source')||undefined) as LedgerFilters['source'],
      });
      setPage(0);
    }}>
      <label className="grid gap-1 text-sm">جهت
        <select name="direction" className={fieldClass} defaultValue=""><option value="">همه</option>
          <option value="income">درآمد</option><option value="expense">هزینه</option>
        </select>
      </label>
      <label className="grid gap-1 text-sm">منبع
        <select name="source" className={fieldClass} defaultValue=""><option value="">همه</option>
          {Object.entries(sources).map(([key,label])=><option key={key} value={key}>{label}</option>)}
        </select>
      </label>
      <label className="grid gap-1 text-sm">دسته
        <Input className="min-h-11" maxLength={100} value={category} onChange={event=>setCategory(event.target.value)}/>
      </label>
      <Button type="submit" variant="outline" className="min-h-11">اعمال فیلتر</Button>
    </form>
    {error?<div className="grid gap-2"><p role="alert" className="text-sm text-red-700">{error}</p>
      <Button className="min-h-11 justify-self-start" variant="outline" onClick={()=>setRetry(value=>value+1)}>بارگیری دوباره</Button></div>:
      !items?<p role="status">در حال بارگیری تراکنش‌ها…</p>:
      !items.length?<p className="text-sm text-muted">تراکنشی برای این فیلترها ثبت نشده است.</p>:<>
        <Table headings={['تاریخ تهران','جهت و مبلغ','شرح و دسته','منبع','عملیات']}>
          {items.slice(0,pageSize).map(item=><tr key={item.id}>
            <td className="whitespace-nowrap"><bdi>{dates.format(new Date(item.occurred_at))}</bdi></td>
            <td className="whitespace-nowrap">{directions[item.direction]} · {money(item.amount_toman)}</td>
            <td className="min-w-28 wrap-anywhere">{item.description||item.category}
              {item.description&&<span className="block text-xs text-muted">{item.category}</span>}
              {item.account&&<bdi className="block text-xs text-muted">{item.account}</bdi>}
            </td>
            <td className="whitespace-nowrap">{sources[item.source]}</td>
            <td><div className="flex gap-1">
              <Button variant="ghost" className="size-11" aria-label="ویرایش تراکنش" onClick={()=>open(item)}><Pencil strokeWidth={1.85}/></Button>
              <Button variant="ghost" className="size-11 text-red-700" aria-label="حذف تراکنش" onClick={()=>open(item,true)}><Trash2 strokeWidth={1.85}/></Button>
            </div></td>
          </tr>)}
        </Table>
        {(page>0||items.length>pageSize)&&<Pager label="صفحه‌بندی دفتر" page={page} previous={()=>setPage(value=>value-1)}
          next={()=>setPage(value=>value+1)} hasNext={items.length>pageSize}/>}
      </>}
    <UnifiedModal ref={dialog} title={editor?.remove?'حذف تراکنش':editor?.item?'ویرایش تراکنش':'ثبت دستی تراکنش'}>
      {editor&&<TransactionEditor key={editor.key} csrf={csrf} onChange={onChange} dialog={dialog}
        edit={editor.item} remove={editor.remove}/>}
    </UnifiedModal>
  </div>;
}

function rowStatus(row:LedgerRow){
  if(row.error||!row.transaction)return <Badge variant="outline" className="text-red-700">ردیف نامعتبر</Badge>;
  if(!row.duplicate_in_input&&!row.duplicate_in_ledger)return <Badge variant="outline" className="text-emerald-700">آمادهٔ ثبت</Badge>;
  return <div className="flex flex-wrap gap-1">
    {row.duplicate_in_input&&<Badge variant="outline" className="text-amber-800">تکراری در ورودی</Badge>}
    {row.duplicate_in_ledger&&<Badge variant="outline" className="text-amber-800">تکراری در دفتر</Badge>}
  </div>;
}

function LedgerImportPanel({csrf,kind,onChange}:{csrf:string;kind:LedgerImport['kind'];onChange:(message:string)=>void}){
  const fileInput=useRef<HTMLInputElement>(null);
  const [file,setFile]=useState<File>();
  const [sms,setSms]=useState('');
  const [preview,setPreview]=useState<LedgerPreview>();
  const [selected,setSelected]=useState<number[]>([]);
  const [page,setPage]=useState(0);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const allowed=preview?selectableLedgerRows(preview.rows):[];
  const enabled=new Set(allowed);
  const checked=new Set(selected);
  const input:LedgerImport|undefined=kind==='sms'?{kind,text:sms}:file?{kind,file}:undefined;

  function clearPreview(){
    setPreview(undefined);setSelected([]);setPage(0);setError('');
  }
  async function load(event:FormEvent){
    event.preventDefault();
    if(!input||busy)return;
    clearPreview();setBusy(true);
    try{
      const data=await ledgerApi.preview(csrf,input);
      setPreview(data);setSelected(selectableLedgerRows(data.rows));
    }catch(cause){setError(errorMessage(cause));}
    finally{setBusy(false);}
  }
  async function apply(){
    if(!input||!preview||!selected.length||busy)return;
    setBusy(true);setError('');
    try{
      const result=await ledgerApi.confirm(csrf,input,{preview_id:preview.preview_id,selected});
      clearPreview();setSms('');setFile(undefined);
      if(fileInput.current)fileInput.current.value='';
      onChange(`${number.format(result.inserted.length)} تراکنش ثبت شد.`+
        (result.duplicate_rows.length?` ${number.format(result.duplicate_rows.length)} ردیف تکراری بود.`:''));
    }catch(cause){setError(errorMessage(cause));}
    finally{setBusy(false);}
  }

  return <div className={panelStyles.cardContent}>
    <form onSubmit={load} className="grid gap-2">
      {kind==='sms'?<label className="grid gap-1 text-sm">چسباندن متن پیامک بانکی
        <Textarea className="min-w-0 resize-y" value={sms} maxLength={65536} required disabled={busy}
          onChange={event=>{setSms(event.target.value);clearPreview();}} placeholder="یک یا چند پیامک را همراه تاریخ تراکنش وارد کنید."/>
      </label>:<label className="grid gap-1 text-sm">فایل صورت‌حساب Excel یا CSV
        <Input className="min-h-11 min-w-0" ref={fileInput} type="file" accept=".xlsx,.csv" required disabled={busy}
          onChange={event=>{setFile(event.target.files?.[0]);clearPreview();}}/>
      </label>}
      <Button className="min-h-11 justify-self-start" type="submit" variant="outline" disabled={busy||!input||kind==='sms'&&!sms.trim()}>پیش‌نمایش</Button>
    </form>
    {busy&&<p role="status" className="text-sm">در حال پردازش ورودی…</p>}
    {error&&<p role="alert" className="text-sm text-red-700">{error}</p>}
    {preview&&<>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" className="min-h-11" variant="outline" disabled={busy||!allowed.length}
          onClick={()=>setSelected(selected.length===allowed.length?[]:allowed)}>
          {allowed.length>0&&selected.length===allowed.length?'برداشتن همهٔ انتخاب‌ها':'انتخاب همهٔ ردیف‌های معتبر'}
        </Button>
        <span className="text-sm">{number.format(selected.length)} ردیف انتخاب شده</span>
      </div>
      <Table headings={['انتخاب','ردیف','جهت و مبلغ','تاریخ تهران','وضعیت']}>
        {preview.rows.slice(page*pageSize,(page+1)*pageSize).map(row=><tr key={row.row}>
          <td><label className="grid size-11 cursor-pointer place-items-center">
            <input type="checkbox" className="size-5 accent-primary" aria-label={`انتخاب ردیف ${number.format(row.row)}`}
              checked={checked.has(row.row)} disabled={busy||!enabled.has(row.row)}
              onChange={event=>setSelected(values=>event.target.checked?[...values,row.row]:values.filter(value=>value!==row.row))}/>
          </label></td>
          <td className="whitespace-nowrap">{row.sheet&&<><bdi>{row.sheet}</bdi> · </>}{number.format(row.record??row.row)}</td>
          <td className="whitespace-nowrap">{row.transaction?<>{directions[row.transaction.direction]} · {money(row.transaction.amount_toman)}
            {row.transaction.description&&<span className="block max-w-48 whitespace-normal break-all text-xs text-muted">{row.transaction.description}</span>}</>:'—'}</td>
          <td className="whitespace-nowrap">{row.transaction?<bdi>{dates.format(new Date(row.transaction.occurred_at))}</bdi>:'—'}</td>
          <td>{rowStatus(row)}</td>
        </tr>)}
      </Table>
      {preview.rows.length>pageSize&&<Pager label="صفحه‌بندی پیش‌نمایش" page={page} previous={()=>setPage(value=>value-1)}
        next={()=>setPage(value=>value+1)} hasNext={(page+1)*pageSize<preview.rows.length}/>}
      <Button className="min-h-11 justify-self-start" disabled={busy||!selected.length} onClick={()=>void apply()}>ثبت ردیف‌های منتخب</Button>
    </>}
  </div>;
}

export function LedgerPanel({csrf,initiallyExpanded=false}:{csrf:string;initiallyExpanded?:boolean}){
  const [month,setMonth]=useState(()=>localTime(new Date()).slice(0,7));
  const [summary,setSummary]=useState<LedgerMonth>();
  const [revision,setRevision]=useState(0);
  const [expanded,setExpanded]=useState(initiallyExpanded);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const detailsId=useId();
  useEffect(()=>{
    if(!month)return;
    const controller=new AbortController();
    setError('');setSummary(undefined);
    void ledgerApi.monthly(month,controller.signal).then(data=>{
      if(!controller.signal.aborted)setSummary(data);
    }).catch(cause=>{if(!controller.signal.aborted)setError(errorMessage(cause));});
    return ()=>controller.abort();
  },[month,revision]);
  useEffect(()=>{
    const refreshSummary=()=>setRevision(value=>value+1);
    window.addEventListener('phase4-ledger-updated',refreshSummary);
    return ()=>window.removeEventListener('phase4-ledger-updated',refreshSummary);
  },[]);
  function refresh(message:string){
    setNotice(message);window.dispatchEvent(new Event('phase4-ledger-updated'));
  }
  const current=summary?.month===month?summary:undefined;
  return <Card dir="rtl" className="mb-3 min-w-0 w-full max-w-full rounded-xl wrap-anywhere">
    <CardHeader className={panelStyles.header}>
      <CardTitle className="flex min-w-0 items-center gap-2 wrap-anywhere"><Wallet size={19} className="text-primary" strokeWidth={1.85} aria-hidden="true"/> جریان نقد دفتر تراکنش‌ها</CardTitle>
      <Button className="min-h-11" variant="outline" aria-expanded={expanded} aria-controls={detailsId}
        onClick={()=>setExpanded(value=>!value)}>{expanded?'بستن دفتر':'بازکردن دفتر ریزتراکنش'}</Button>
    </CardHeader>
    <CardContent className={panelStyles.cardContent}>
      <label className="grid max-w-56 gap-1 text-sm">ماه میلادی، به وقت تهران
        <Input dir="ltr" className="min-h-11" type="month" value={month} onChange={event=>setMonth(event.target.value)}/>
      </label>
      {error?<div className="grid gap-2"><p role="alert" className="text-sm text-red-700">{error}</p>
        <Button variant="outline" className="min-h-11 justify-self-start" onClick={()=>setRevision(value=>value+1)}>بارگیری دوباره</Button>
      </div>:current?<dl className="m-0 grid gap-2 sm:grid-cols-3">
        {(['درآمد','هزینه','خالص ماه'] as const).map((label,index)=><div key={label} className="rounded-lg border border-border bg-canvas p-3">
          <dt className="text-sm text-muted">{label}</dt>
          <dd className="m-0 break-words font-bold">{money([current.income_toman,current.expense_toman,current.net_toman][index])}</dd>
        </div>)}
      </dl>:<p role="status" className="text-sm">{month?'در حال بارگیری خلاصه…':'ماه را انتخاب کنید.'}</p>}
      {notice&&<p role="status" className="text-sm text-emerald-800">{notice}</p>}
      <div id={detailsId} hidden={!expanded}>
        {expanded&&<Tabs defaultValue="list" dir="rtl" className="min-w-0">
          <TabsList className="h-auto max-w-full flex-wrap justify-start gap-1">
            <TabsTrigger className="min-h-11" value="list">تراکنش‌ها</TabsTrigger>
            <TabsTrigger className="min-h-11" value="tabular"><FileUp strokeWidth={1.85} aria-hidden="true"/> صورت‌حساب</TabsTrigger>
            <TabsTrigger className="min-h-11" value="sms"><MessageSquareText strokeWidth={1.85} aria-hidden="true"/> پیامک بانکی</TabsTrigger>
          </TabsList>
          <TabsContent value="list" className="min-w-0 max-w-full"><LedgerList csrf={csrf} revision={revision} onChange={refresh}/></TabsContent>
          <TabsContent value="tabular" className="min-w-0 max-w-full"><LedgerImportPanel csrf={csrf} kind="tabular" onChange={refresh}/></TabsContent>
          <TabsContent value="sms" className="min-w-0 max-w-full"><LedgerImportPanel csrf={csrf} kind="sms" onChange={refresh}/></TabsContent>
        </Tabs>}
      </div>
    </CardContent>
  </Card>;
}
