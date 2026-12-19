'use client';

import {panelStyles} from './panel-slots';

import {useEffect,useRef,useState,type FormEvent} from 'react';
import {Check,PenLine,Wallet} from 'lucide-react';
import {Popover} from 'radix-ui';
import {Button} from '../components/ui/button';
import {Badge} from '../components/ui/badge';
import {Card,CardContent,CardHeader,CardTitle} from '../components/ui/card';
import {Input} from '../components/ui/input';
import {Progress} from '../components/ui/progress';
import {UnifiedModal} from './unified-modal';
import {CurrencyInput,amountInToman} from './money-field';
import {persianError} from './persian-errors';
import {billingApi,type BillingPlan,type BillingUsage,type PaymentOrder,type PlanCode} from '../history/client';

const number=new Intl.NumberFormat('fa-IR');
export const moduleLabels:Record<string,string>={
  chat:'مربی هوشمند',profile:'داشبورد مالی',learning:'دوره‌های آموزشی',assessments:'آزمون‌ها',
  actions:'برنامه اقدام',consultation:'مشاوره تخصصی',documents:'ورود اسناد',ledger:'دفتر تراکنش‌ها',organization:'خدمات سازمانی',
};
const paymentLabels={pending:'در انتظار تأیید',verified:'تأییدشده',failed:'ناموفق',cancelled:'لغوشده'} as const;

export function UsageMeter({label,used,limit}:{label:string;used:number;limit:number}){
  return <div className="grid gap-1">
    <div className="flex flex-wrap justify-between gap-2 text-sm"><span>{label}</span>
      <span>{number.format(used)} از {number.format(limit)}</span></div>
    <Progress aria-label={label} value={limit===0?1:used} max={Math.max(1,limit)}/>
    <span className="text-xs text-muted">{number.format(Math.max(0,limit-used))} باقی‌مانده</span>
  </div>;
}

export function BillingUsageCard({usage}:{usage:BillingUsage}){
  return <Card>
    <CardHeader><CardTitle className="flex min-w-0 flex-wrap items-center gap-2"><Wallet size={19}/>پلن فعال
      <Badge variant="success">{usage.plan.title}</Badge>
      {usage.subscription?.mode==='sandbox'&&<Badge variant="reference">آزمایشی</Badge>}
    </CardTitle></CardHeader>
    <CardContent className={panelStyles.cardContent}>
      <p className="text-sm text-muted">بازهٔ مصرف ماهانه <bdi>{usage.period_start}</bdi> تا <bdi>{usage.period_end}</bdi></p>
      <UsageMeter label="تعداد پرسش" used={usage.questions} limit={usage.plan.question_limit}/>
      <UsageMeter label="توکن" used={usage.tokens} limit={usage.plan.token_limit}/>
      <p className="text-xs text-muted">مصرف توکن بر مبنای گزارش‌های قابل دسترس مدل ثبت می‌شود.</p>
      <p className="text-sm">مبلغ ماهانهٔ پلن {number.format(usage.plan.price_toman)} تومان</p>
      {usage.subscription&&<p className="text-sm text-muted">اعتبار اشتراک تا {new Date(usage.subscription.expires_at).toLocaleDateString('fa-IR')}</p>}
    </CardContent>
  </Card>;
}

export function BillingPlanCard({plan,activeTier,busy,onUpgrade}:{plan:BillingPlan;activeTier:number;busy:boolean;onUpgrade:()=>void}){
  return <Card asChild><article className="grid gap-3 p-4">
    <div className={panelStyles.header}>
      <CardTitle>{plan.title}</CardTitle>{plan.tier===activeTier&&<Badge variant="success">پلن فعال</Badge>}
    </div>
    <p className="font-semibold">{number.format(plan.price_toman)} تومان <span className="text-sm font-normal text-muted">در ماه</span></p>
    <dl className="grid gap-1 text-sm">
      <div className="flex justify-between gap-2"><dt>سقف پرسش</dt><dd>{number.format(plan.question_limit)}</dd></div>
      <div className="flex justify-between gap-2"><dt>سقف توکن</dt><dd>{number.format(plan.token_limit)}</dd></div>
    </dl>
    <ul className="grid gap-1 text-sm">{plan.modules.map(module=><li key={module} className="flex items-center gap-1"><Check className="shrink-0 text-progress" size={16}/>{moduleLabels[module]??module}</li>)}</ul>
    {plan.tier>activeTier&&<Button disabled={busy} aria-label={'ارتقای پلن به '+plan.title} onClick={onUpgrade}>ارتقای پلن</Button>}
  </article></Card>;
}

export function BillingUsagePopover({onManage,refreshKey}:{onManage:()=>void;refreshKey:string}){
  const [open,setOpen]=useState(false);
  const [usage,setUsage]=useState<BillingUsage|null>(null);
  const [error,setError]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    setError('');
    void billingApi.usage(controller.signal).then(result=>{
      if(!controller.signal.aborted)setUsage(result);
    }).catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));});
    return ()=>controller.abort();
  },[open,refreshKey]);
  const remaining=(used:number,limit:number)=>limit>0?Math.max(0,Math.min(100,100*(limit-used)/limit)):0;
  const percent=usage?Math.round(Math.min(remaining(usage.questions,usage.plan.question_limit),remaining(usage.tokens,usage.plan.token_limit))):null;
  return <Popover.Root open={open} onOpenChange={setOpen}>
    <Popover.Trigger asChild><Button variant="ghost" size="icon" className="size-11 shrink-0" aria-label="مصرف و پلن"
      title="مصرف و پلن">
      <svg viewBox="0 0 36 36" className="size-8! shrink-0" aria-hidden="true">
        <circle cx="18" cy="18" r="13" fill="none" stroke="currentColor" strokeOpacity=".2" strokeWidth="3"/>
        {percent!==null&&<circle cx="18" cy="18" r="13" fill="none" stroke="currentColor" strokeWidth="3"
          pathLength="100" strokeDasharray={percent+' 100'} strokeLinecap="round" transform="rotate(-90 18 18)" className="text-primary"/>}
        <text x="18" y="21" textAnchor="middle" fill="currentColor" fontSize="9">{percent===null?'—':number.format(percent)}</text>
      </svg>
    </Button></Popover.Trigger>
    <Popover.Portal><Popover.Content side="top" align="end" sideOffset={8} collisionPadding={12} dir="rtl"
      className="z-[70] grid w-64 max-w-[calc(100vw-24px)] gap-2 rounded-xl border border-border bg-surface p-3 text-sm text-foreground shadow-lg outline-none">
      <strong>پلن و مصرف ماهانه</strong>
      {usage?<><span>{usage.plan.title}</span><p>{number.format(percent??0)}٪ از سهمیهٔ محدودکننده باقی مانده است.</p></>:
        <p role="status">{error||'در حال بارگیری…'}</p>}
      {error&&usage&&<p role="alert" className="text-xs text-muted">بازخوانی مصرف انجام نشد.</p>}
      <Button variant="outline" onClick={()=>{setOpen(false);onManage();}}>مدیریت پلن و مصرف</Button>
    </Popover.Content></Popover.Portal>
  </Popover.Root>;
}

export function BillingUsageSummary({onUsage}:{onUsage?:(usage:BillingUsage)=>void}){
  const [usage,setUsage]=useState<BillingUsage|null>(null);
  const [error,setError]=useState('');
  const [refresh,setRefresh]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    setError('');
    void billingApi.usage(controller.signal).then(result=>{
      if(!controller.signal.aborted){setUsage(result);onUsage?.(result);}
    }).catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));});
    return ()=>controller.abort();
  },[refresh]);
  if(error)return <div role="alert" className="grid gap-2"><p>{error}</p><Button variant="outline" onClick={()=>setRefresh(value=>value+1)}>تلاش مجدد</Button></div>;
  return usage?<BillingUsageCard usage={usage}/>:<p role="status">در حال بارگیری مصرف ماهانه…</p>;
}

export function BillingPanel({csrf,onUsage}:{csrf:string;onUsage?:(usage:BillingUsage)=>void}){
  const [plans,setPlans]=useState<BillingPlan[]>([]);
  const [usage,setUsage]=useState<BillingUsage|null>(null);
  const [orders,setOrders]=useState<PaymentOrder[]>([]);
  const [busy,setBusy]=useState(false);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [refresh,setRefresh]=useState(0);
  const retry=useRef<{code:PlanCode;key:string}|null>(null);
  async function load(signal?:AbortSignal){
    const [catalog,current,payments]=await Promise.all([billingApi.plans(signal),billingApi.usage(signal),billingApi.orders(signal)]);
    if(!signal?.aborted){setPlans(catalog);setUsage(current);setOrders(payments);onUsage?.(current);}
  }
  useEffect(()=>{
    const controller=new AbortController();setLoading(true);setError('');
    void load(controller.signal).catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[refresh]);
  function saveOrder(order:PaymentOrder){
    setOrders(current=>[order,...current.filter(item=>item.id!==order.id)]);
  }
  async function start(plan:BillingPlan){
    setBusy(true);setError('');setNotice('');
    try{
      if(retry.current?.code!==plan.code)retry.current={code:plan.code,key:crypto.randomUUID()};
      const order=await billingApi.start(csrf,plan.code,retry.current.key);
      saveOrder(order);retry.current=null;
      setNotice(order.mode==='sandbox'?'سفارش آزمایشی ثبت شد. آن را در بخش پرداخت‌ها تأیید کنید.':'سفارش ثبت شد. پرداخت را در درگاه انجام دهید.');
    }catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  async function confirm(order:PaymentOrder,outcome:'verified'|'cancelled'){
    setBusy(true);setError('');setNotice('');
    try{
      const changed=await billingApi.callback(csrf,order,outcome);
      saveOrder(changed);
      if(changed.status==='verified'){
        // Verification is committed by the API even if reading the refreshed usage fails.
        setUsage(null);
        const current=await billingApi.usage();
        setUsage(current);onUsage?.(current);
        setNotice('پرداخت تأیید شد و پلن فعال به‌روزرسانی شد.');
      }else setNotice(paymentLabels[changed.status]);
      setOrders(await billingApi.orders());
    }catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  // Existing pending orders can be resumed after a refresh or a provider redirect.
  const pending=orders.filter(order=>order.status==='pending');
  return <div dir="rtl" className={panelStyles.root}>
    {loading?<p role="status">در حال بارگیری پلن و پرداخت‌ها…</p>:<>
      {usage&&<BillingUsageCard usage={usage}/>}
      {error&&<div role="alert" className="grid gap-2"><p>{error}</p><Button variant="outline" disabled={busy} onClick={()=>setRefresh(value=>value+1)}>به‌روزرسانی وضعیت</Button></div>}
      {notice&&<p role="status" className="text-progress">{notice}</p>}
      {pending.length>0&&<section aria-label="سفارش‌های در انتظار" className="grid gap-2">
        <h3 className="font-semibold">پرداخت‌های در انتظار</h3>
        {pending.map(order=><Card key={order.id}><CardContent className={panelStyles.cardContent}>
          <div className={panelStyles.actions}><Badge variant="outline">{paymentLabels[order.status]}</Badge>
            <Badge variant="reference">{order.mode==='sandbox'?'پرداخت آزمایشی':'درگاه پرداخت'}</Badge></div>
          <p>{plans.find(plan=>plan.code===order.plan_code)?.title??order.plan_code} · {number.format(order.amount_toman)} تومان</p>
          {order.mode==='sandbox'&&<p className="text-sm text-muted">در تأیید آزمایشی هیچ مبلغی دریافت نمی‌شود.</p>}
          <div className={panelStyles.actions}>
            {order.mode==='gateway'&&order.checkout_url&&/^https:\/\//.test(order.checkout_url)&&<Button asChild variant="outline"><a href={order.checkout_url}>ادامه در درگاه پرداخت</a></Button>}
            <Button disabled={busy||!order.authority} onClick={()=>void confirm(order,'verified')}>{order.mode==='sandbox'?'تأیید پرداخت آزمایشی':'بررسی نتیجهٔ پرداخت'}</Button>
            {order.mode==='sandbox'&&<Button variant="outline" disabled={busy||!order.authority} onClick={()=>void confirm(order,'cancelled')}>لغو سفارش</Button>}
          </div>
        </CardContent></Card>)}
      </section>}
      {usage&&<section className="grid gap-3" aria-label="مقایسه پلن‌ها">
        <h3 className="font-semibold">مقایسهٔ پلن‌ها</h3>
        <div className={panelStyles.grid}>{plans.map(plan=><BillingPlanCard key={plan.code} plan={plan}
          activeTier={usage.plan.tier} busy={busy||pending.length>0} onUpgrade={()=>void start(plan)}/>)}</div>
      </section>}
      {orders.some(order=>order.status!=='pending')&&<section className="grid gap-2">
        <h3 className="font-semibold">سوابق پرداخت</h3>
        {orders.filter(order=>order.status!=='pending').map(order=><Card key={order.id}><CardContent className="flex flex-wrap justify-between gap-2">
          <span>{plans.find(plan=>plan.code===order.plan_code)?.title??order.plan_code} · {number.format(order.amount_toman)} تومان</span>
          <Badge variant={order.status==='verified'?'success':'outline'}>{paymentLabels[order.status]}{order.mode==='sandbox'?' · آزمایشی':''}</Badge>
        </CardContent></Card>)}
      </section>}
    </>}
  </div>;
}

export function BillingAdminPanel({csrf}:{csrf:string}){
  const [plans,setPlans]=useState<BillingPlan[]>([]);
  const [selected,setSelected]=useState<BillingPlan|null>(null);
  const [questions,setQuestions]=useState('');
  const [tokens,setTokens]=useState('');
  const [price,setPrice]=useState('');
  const [error,setError]=useState('');
  const [editError,setEditError]=useState('');
  const [notice,setNotice]=useState('');
  const [busy,setBusy]=useState(false);
  const [loading,setLoading]=useState(true);
  const [refresh,setRefresh]=useState(0);
  const dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{
    const controller=new AbortController();setLoading(true);setError('');
    void billingApi.plans(controller.signal).then(items=>{if(!controller.signal.aborted)setPlans(items);})
      .catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[refresh]);
  function open(plan:BillingPlan){
    setSelected(plan);setQuestions(String(plan.question_limit));setTokens(String(plan.token_limit));setPrice(String(plan.price_toman));
    setEditError('');dialog.current?.showModal();
  }
  async function save(event:FormEvent){
    event.preventDefault();
    if(!selected)return;
    const q=Number(questions),t=Number(tokens),amount=amountInToman(price,'toman');
    if(!questions.trim()||!tokens.trim()||!Number.isInteger(q)||!Number.isInteger(t)||q<0||t<0||q>1e9||t>1e9||
      amount===null||amount>1_000_000_000_000n||(amount===0n)!==(selected.code==='basic')){
      setEditError('سقف‌ها و مبلغ معتبر نیستند. مبلغ پلن پایه باید صفر باشد.');return;
    }
    setBusy(true);setEditError('');
    try{
      const updated=await billingApi.updatePlan(csrf,selected.code,{question_limit:q,token_limit:t,price_toman:Number(amount)});
      setPlans(items=>items.map(item=>item.code===updated.code?updated:item));setNotice('پلن به‌روزرسانی شد.');dialog.current?.close();
    }catch(cause){setEditError(persianError(cause));}
    finally{setBusy(false);}
  }
  return <div dir="rtl" className={panelStyles.root}>
    <h2 className={panelStyles.title}>مدیریت پلن‌ها و سقف مصرف</h2>
    {loading&&<p role="status">در حال بارگیری پلن‌ها…</p>}
    {error&&<div role="alert" className="grid gap-2"><p>{error}</p><Button variant="outline" onClick={()=>setRefresh(value=>value+1)}>تلاش مجدد</Button></div>}
    {notice&&<p role="status">{notice}</p>}
    <div className={panelStyles.grid}>{plans.map(plan=><Card key={plan.code}><CardContent className={panelStyles.cardContent}>
      <CardTitle>{plan.title}</CardTitle>
      <p>پرسش {number.format(plan.question_limit)} · توکن {number.format(plan.token_limit)}</p>
      <p>{number.format(plan.price_toman)} تومان</p>
      <Button variant="outline" aria-label={'ویرایش سقف '+plan.title} disabled={busy} onClick={()=>open(plan)}><PenLine/>ویرایش سقف و قیمت</Button>
    </CardContent></Card>)}</div>
    <UnifiedModal ref={dialog} title={selected?'ویرایش '+selected.title:'ویرایش پلن'}>
      <form className="grid gap-3" onSubmit={save}>
        <label className="grid gap-1">سقف پرسش ماهانه<Input type="number" dir="ltr" min={0} max={1e9} step={1} required value={questions} disabled={busy} onChange={event=>setQuestions(event.target.value)}/></label>
        <label className="grid gap-1">سقف توکن ماهانه<Input type="number" dir="ltr" min={0} max={1e9} step={1} required value={tokens} disabled={busy} onChange={event=>setTokens(event.target.value)}/></label>
        <CurrencyInput label="مبلغ ماهانه (تومان)" required value={price} onChange={setPrice}/>
        {editError&&<p role="alert">{editError}</p>}
        <Button type="submit" disabled={busy}>ذخیرهٔ پلن</Button>
      </form>
    </UnifiedModal>
  </div>;
}
