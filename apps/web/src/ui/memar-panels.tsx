'use client';

import {ShellProgress} from './shell-icons';
import {ArrowLeft,ChartPie,ClipboardCheck,Coins,FileStack,Lightbulb,Pencil,ShieldCheck,ShoppingCart,Wallet} from 'lucide-react';
import {Button} from '../components/ui/button';
import {Badge} from '../components/ui/badge';
import {Card,CardTitle} from '../components/ui/card';
import {Input as UiInput} from '../components/ui/input';
import {Progress} from '../components/ui/progress';
import {FormError,persianError} from './persian-errors';

import {useEffect,useId,useRef,useState,type ReactNode} from 'react';
import {createPortal} from 'react-dom';
import {UnifiedModal,ModalActions} from './unified-modal';
import {SectionGuideCard} from './section-guide-card';
import {MoneyField,MonthsField} from './money-field';
import {BidiText} from './answer-markdown';
import type {ChatUiCard} from '../history/client';

const labels={
  purchase_filter:'فیلتر خرید و هزینه‌فرصت',investment_charter:'منشور و ۴ گام سرمایه‌گذاری',
  risk_insurance_checklist:'پوشش ریسک و بیمهٔ دارایی‌ها',money_beliefs:'اصلاح نگرش‌های نادرست دربارهٔ پول',
} as const;
type Kind=keyof typeof labels;
const worksheetInfo={
  purchase_filter:{icon:ShoppingCart,tone:'bg-blue-50 text-blue-700',description:'ضرورت خرید، گزینه‌های جایگزین و هزینه‌فرصت را مقایسه کنید.'},
  investment_charter:{icon:ClipboardCheck,tone:'bg-violet-50 text-violet-700',description:'هدف، راهبرد و قدم‌های اجرایی سرمایه‌گذاری را ثبت کنید.'},
  risk_insurance_checklist:{icon:ShieldCheck,tone:'bg-emerald-50 text-emerald-700',description:'پوشش بیمهٔ دارایی‌ها را مرور و موارد نیازمند پیگیری را پیدا کنید.'},
  money_beliefs:{icon:Lightbulb,tone:'bg-amber-50 text-amber-800',description:'باورهای مالی را به جایگزین‌های عملی و تمرین تبدیل کنید.'},
} satisfies Record<Kind,{icon:typeof Wallet;tone:string;description:string}>;

type Asset={title:string;amount:string;asset_class:string;is_income_generating:boolean;is_insured:boolean;risk_insurance_plan:string};
type Cash={title:string;amount:string};
type Debt={title:string;lender:string;received_amount:string;finance_cost:string;balance:string;
  monthly_installment:string;remaining_installments:number;settlement_date:string|null};
type Fund='emergency'|'savings'|'giving';
type FundData={bank?:string;account?:string;goals?:string[]};
type Split='needs'|'wants'|'funds';
type FinancialForm={monthly_income:string;monthly_expenses:string;monthly_installments:string;emergency_fund:string;
  emergency_fund_balance:string;savings_fund_balance:string;giving_fund_balance:string;emergency_months_target:number;
  monthly_needs_amount:string;monthly_wants_amount:string;monthly_housing_rent:string;currency_input_unit:'toman';
  funds_meta_json:Partial<Record<Fund,FundData>>;cash_items_json:Cash[];assets_json:Asset[];debts_json:Debt[]};
type Funds={emergency_months_target:number;emergency_target:string;is_emergency_complete:boolean;
  emergency_progress_pct:number|null;balances:Record<Fund,string>;
  monthly_rates_pct:Record<Fund,number>;monthly_contributions:Record<Fund,string>};
type Summary={three_funds:Funds;balance_sheet:{cash_total:string;funds_total:string;assets_total:string;
  debts_total:string;net_worth:string;income_generating_ratio_pct:number|null;insured_assets_ratio_pct:number|null};
  budget_circle:{shares_of_income_pct:Record<Split,number|null>;shares_of_expenses_pct:Record<Split,number|null>;
    shares_of_allocated_pct:Record<Split,number|null>;housing_debt_ratio_pct:number|null;
    housing_debt_cap_pct:number;is_over_housing_debt_cap:boolean}};
type ProfileResponse={profile:FinancialForm|null;summary:Summary|null;rules:Record<string,number>};
type Purchase={really_need:boolean;need_now:boolean;has_alternative:boolean;amount:string;opportunity_note:string};
type Charter={goal:string;strategy:string;risk_plan:string;actions:string[]};
type Risk={assets:Pick<Asset,'title'|'is_insured'|'risk_insurance_plan'>[]};
type Beliefs={beliefs:{belief:string;replacement:string;practice:string}[]};
type Worksheet={id:string;worksheet_type:Kind;title:string;status:'draft'|'active'|'completed';
  payload_json:Purchase|Charter|Risk|Beliefs;
  computed_summary_json:{recommendation?:string;annual_rate_pct?:number;opportunity_cost?:Record<string,string>;
    completed_steps?:number;item_count?:number;uninsured_count?:number}};
type Editor=Omit<Worksheet,'id'|'computed_summary_json'>&{id?:string;computed_summary_json?:Worksheet['computed_summary_json']};

const fundsNames={emergency:'صندوق اضطراری',savings:'صندوق پس‌انداز',giving:'صندوق یاری دیگران'};
const fundKeys=['emergency','savings','giving'] as const;
const fundAmounts={emergency:'emergency_fund_balance',savings:'savings_fund_balance',giving:'giving_fund_balance'} as const;
const currency=new Intl.NumberFormat('fa-IR');
const percent=new Intl.NumberFormat('fa-IR',{maximumFractionDigits:2});
const amount=(value:string)=>currency.format(BigInt(value)).replace(/\u200e/g,'')+' تومان';
const pct=(value:number|null|undefined)=>value==null?'—':percent.format(value).replace(/\u200e/g,'')+'٪';
const recommendations:Record<string,string>={decline:'انصراف',defer:'تعویق',consider_alternative:'بررسی جایگزین',buy:'خرید'};
const emptyPurchase:Purchase={really_need:false,need_now:false,has_alternative:false,amount:'',
  opportunity_note:''};
const emptyCharter:Charter={goal:'',strategy:'',risk_plan:'',actions:[]};
const freshPayload={purchase_filter:emptyPurchase,investment_charter:emptyCharter,risk_insurance_checklist:{assets:[]},
  money_beliefs:{beliefs:[]}};
const emptyAsset:Asset={title:'',amount:'',asset_class:'',is_income_generating:false,is_insured:false,risk_insurance_plan:''};
const emptyDebt:Debt={title:'',lender:'',received_amount:'0',finance_cost:'0',balance:'',monthly_installment:'',
  remaining_installments:0,settlement_date:null};
const fresh=(kind:Kind):Editor=>({worksheet_type:kind,title:labels[kind],status:'draft',payload_json:freshPayload[kind]});

async function request<T>(csrf:string,path:string,method='GET',body?:unknown,signal?:AbortSignal):Promise<T>{
  const response=await fetch('/api/history/'+path,{method,signal,credentials:'same-origin',cache:'no-store',
    ...(body===undefined?{}:{headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(body)})});
  const data=await response.json().catch(()=>null);
  if(!response.ok)throw new FormError(response.status);
  return data as T;
}

function Input({label,value,onChange,required=false,type='text'}:{
  label:string;value:string;onChange:(value:string)=>void;required?:boolean;type?:'text'|'date'|'number';
}){
  return <label>{label}<UiInput data-slot="input" type={type} required={required} value={value}
    onChange={event=>onChange(event.target.value)}/></label>;
}

function Check({label,value,onChange}:{label:string;value:boolean;onChange:(value:boolean)=>void}){
  return <label className="coach-choice"><input type="checkbox" checked={value}
    onChange={event=>onChange(event.target.checked)}/>{label}</label>;
}

function Area({label,value,onChange,limit=500}:{label:string;value:string;onChange:(value:string)=>void;limit?:number}){
  return <label>{label}<textarea value={value} maxLength={limit} rows={2}
    onChange={event=>onChange(event.target.value)}/></label>;
}

function FundSummary({funds,meta}:{funds:Funds;meta:FinancialForm['funds_meta_json']}){
  return <section>
    <h3>سه صندوق مالی</h3>
    <label>پیشرفت صندوق اضطراری ({currency.format(funds.emergency_months_target)} ماه)
      <ShellProgress label="پوشش صندوق اضطراری" value={funds.emergency_progress_pct??0}/>
      <bdi dir="ltr">{pct(funds.emergency_progress_pct)}</bdi> · <BidiText text={amount(funds.emergency_target)}/>
    </label>
    {funds.is_emergency_complete&&<p><strong>ارتقای خودکار پس‌انداز به {pct(funds.monthly_rates_pct.savings)}</strong></p>}
    <dl className="coach-metrics">{fundKeys.map(kind=><div key={kind}><dt>{fundsNames[kind]}</dt>
      <dd><BidiText text={amount(funds.balances[kind])}/></dd>
      {meta[kind]?.bank&&<dd>{meta[kind]?.bank}</dd>}
      <dd>واریز پیشنهادی ماهانه · <bdi dir="ltr">{pct(funds.monthly_rates_pct[kind])}</bdi> · <BidiText text={amount(funds.monthly_contributions[kind])}/></dd>
    </div>)}</dl>
  </section>;
}

const slices=[['needs','نیاز','#0f766e'],['wants','خواسته','#6d28d9'],['funds','صندوق‌ها','#b45309']] as const;

function NeedsCircle({budget}:{budget:Summary['budget_circle']}){
  let offset=0;
  return <section>
    <h3>دایرهٔ نیاز و خواسته</h3>
    <svg viewBox="0 0 42 42" role="img" aria-label="توزیع مبالغ نیاز، خواسته و واریز پیشنهادی صندوق‌ها"
      style={{width:170,maxWidth:'100%',display:'block',marginInline:'auto'}}>
      <circle cx="21" cy="21" r="15.9155" fill="none" stroke="#e2e8f0" strokeWidth="8"/>
      {slices.map(([key,,color])=>{
        const current=budget.shares_of_allocated_pct[key]??0,start=offset;
        offset+=current;
        return current>0?<circle key={key} cx="21" cy="21" r="15.9155" fill="none" stroke={color} strokeWidth="8"
          strokeDasharray={current+' '+(100-current)} strokeDashoffset={-start} transform="rotate(-90 21 21)"/>:null;
      })}
    </svg>
    <ul>{slices.map(([key,label,color])=><li key={key}><strong style={{color}}>{label}</strong> ·
      از درآمد <bdi dir="ltr">{pct(budget.shares_of_income_pct[key])}</bdi> ·
      از هزینهٔ ماهانه <bdi dir="ltr">{pct(budget.shares_of_expenses_pct[key])}</bdi></li>)}</ul>
    <p role={budget.is_over_housing_debt_cap?'alert':undefined}
      style={budget.is_over_housing_debt_cap?{background:'#fef2f2',color:'#991b1b',padding:10,borderRadius:8}:undefined}>
      اجاره و اقساط · <bdi dir="ltr">{pct(budget.housing_debt_ratio_pct)}</bdi> از درآمد
      {budget.is_over_housing_debt_cap&&<>، بالاتر از سقف <bdi dir="ltr">{pct(budget.housing_debt_cap_pct)}</bdi>.</>}
    </p>
  </section>;
}

function Rows<T,>({title,values,change,empty,render}:{title:string;values:T[];change:(rows:T[])=>void;
  empty:T;render:(row:T,change:(row:T)=>void)=>React.ReactNode}){
  return <section className="coach-group"><h4 className="coach-group-title">{title}</h4>
    {values.map((row,index)=><div key={index} className="coach-fields">
      {render(row,next=>change(values.map((item,i)=>i===index?next:item)))}
      <button type="button" className="secondary" onClick={()=>change(values.filter((_,i)=>i!==index))}>حذف ردیف</button>
    </div>)}
    <button type="button" className="secondary" disabled={values.length>=50}
      onClick={()=>change([...values,empty])}>افزودن ردیف</button>
  </section>;
}

const sectionTitles={cash:'ویرایش جریان نقد ماهانه',funds:'ویرایش مدل سه‌صندوقی',balance:'ویرایش جزئیات بودجه و ترازنامه'};
type FinanceSection=keyof typeof sectionTitles;
const budgetLabels={monthly_needs_amount:'نیاز ماهانه',monthly_wants_amount:'خواستهٔ ماهانه',monthly_housing_rent:'اجارهٔ ماهانه'};
type BudgetField=keyof typeof budgetLabels;
const budgetFields=Object.keys(budgetLabels) as BudgetField[];

export function EditSection({label,onClick,disabled=false,text='ویرایش'}:{
  label:string;onClick:()=>void;disabled?:boolean;text?:string;
}){
  return <Button variant="outline" className="financial-edit shrink-0 rounded-full px-3 text-xs" disabled={disabled}
    aria-label={text==='ویرایش'?'ویرایش '+label:text} onClick={onClick}>
    <Pencil aria-hidden="true" size={15} strokeWidth={1.85}/> {text}
  </Button>;
}

function emptyProfile(rules:ProfileResponse['rules']):FinancialForm{
  return {currency_input_unit:'toman',monthly_income:'0',monthly_expenses:'0',monthly_installments:'0',
    emergency_fund:'0',emergency_fund_balance:'0',savings_fund_balance:'0',giving_fund_balance:'0',
    emergency_months_target:rules.memar_emergency_months_default,
    monthly_needs_amount:'0',monthly_wants_amount:'0',monthly_housing_rent:'0',
    funds_meta_json:{},cash_items_json:[],assets_json:[],debts_json:[]};
}

export function MemarProfile({csrf,refresh,onSave,cashTarget,indicators,onBalanceData}:{
  csrf:string;refresh:number;onSave:()=>void;cashTarget:HTMLElement|null;indicators:ReactNode;onBalanceData:(hasBalances:boolean)=>void;
}){
  const formId=useId();
  const dialog=useRef<HTMLDialogElement>(null);
  const [data,setData]=useState<ProfileResponse>();
  const [form,setForm]=useState<FinancialForm>();
  const [editing,setEditing]=useState<FinanceSection>();
  const [budgetRows,setBudgetRows]=useState<BudgetField[]>([]);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [editError,setEditError]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    void request<ProfileResponse>(csrf,'profile/memar-summary','GET',undefined,controller.signal)
      .then(result=>{
        if(controller.signal.aborted)return;
        setData(result);
        const sheet=result.summary?.balance_sheet;
        onBalanceData(Boolean(sheet&&[sheet.cash_total,sheet.funds_total,sheet.assets_total,sheet.debts_total].some(amount=>BigInt(amount)!==0n)));
        setError('');
      })
      .catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));});
    return ()=>controller.abort();
  },[csrf,refresh,onBalanceData]);
  const summary=data?.summary;
  const rules=data?.rules;
  const stored=data?.profile;
  function open(section:FinanceSection){
    if(!data||busy||dialog.current?.open)return;
    const initial=data.profile??emptyProfile(data.rules);
    setForm(initial);
    setBudgetRows(budgetFields.filter(key=>BigInt(initial[key])!==0n));
    setEditing(section);
    setEditError('');
    dialog.current?.showModal();
  }
  function change(patch:Partial<FinancialForm>){setForm(current=>current?{...current,...patch}:current);}
  async function save(){
    if(!form||!editing||busy)return;
    setBusy(true);setEditError('');
    try{
      const latest=await request<ProfileResponse>(csrf,'profile/memar-summary');
      const current=latest.profile??emptyProfile(latest.rules);
      const base={currency_input_unit:'toman',monthly_income:current.monthly_income,monthly_expenses:current.monthly_expenses,
        monthly_installments:current.monthly_installments,emergency_fund:current.emergency_fund};
      let changes:Partial<FinancialForm>;
      if(editing==='cash'){
        if(JSON.stringify(stored?.debts_json??[])!==JSON.stringify(current.debts_json)){
          throw new FormError(409);
        }
        changes={monthly_income:form.monthly_income,monthly_expenses:form.monthly_expenses,
          monthly_installments:form.monthly_installments,...(form.debts_json.length?{debts_json:form.debts_json}:{})};
      }else if(editing==='funds'){
        const funds_meta_json=Object.fromEntries(Object.entries(form.funds_meta_json).map(([key,meta])=>
          [key,{...meta,...(meta.goals?{goals:meta.goals.map(goal=>goal.trim()).filter(Boolean)}:{})}]));
        changes={emergency_fund:form.emergency_fund_balance,emergency_fund_balance:form.emergency_fund_balance,
          savings_fund_balance:form.savings_fund_balance,giving_fund_balance:form.giving_fund_balance,
          emergency_months_target:form.emergency_months_target,funds_meta_json};
      }else{
        changes={monthly_needs_amount:form.monthly_needs_amount,monthly_wants_amount:form.monthly_wants_amount,
          monthly_housing_rent:form.monthly_housing_rent,cash_items_json:form.cash_items_json,
          assets_json:form.assets_json,debts_json:form.debts_json,
          ...(current.debts_json.length&&!form.debts_json.length?{monthly_installments:'0'}:{})};
      }
      const changed=await request<ProfileResponse>(csrf,'profile/memar-summary','PUT',{...base,...changes});
      setData(changed);
      dialog.current?.close();
      onSave();
    }catch(cause){setEditError(persianError(cause));}
    finally{setBusy(false);}
  }
  const balances=fundKeys.map(kind=>Number(summary?.three_funds.balances[kind]??0));
  const total=balances.reduce((sum,value)=>sum+value,0);
  let offset=0;
  return <>
    {cashTarget&&createPortal(<EditSection label="جریان نقد ماهانه" disabled={!data} onClick={()=>open('cash')}/>,cashTarget)}
    <div className="mb-3 grid gap-3 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
      <Card className="funds-overview rounded-2xl p-4">
        <div className="financial-card-heading">
          <CardTitle className="flex items-center gap-2"><ChartPie className="text-primary" size={19} aria-hidden="true" strokeWidth={1.85}/> مدل سه‌صندوقی</CardTitle>
          <EditSection label="مدل سه‌صندوقی" disabled={!data} onClick={()=>open('funds')}/>
        </div>
        <div className="mt-2 grid items-center gap-3 sm:grid-cols-[6rem_minmax(0,1fr)]">
          <svg className="fund-donut mx-auto w-24" viewBox="0 0 120 120" role="img" aria-label="سهم صندوق‌ها از مجموع موجودی">
            <circle cx="60" cy="60" r="46" fill="none" stroke="#e2e8f0" strokeWidth="14"/>
            {balances.map((value,index)=>{
              const share=total?100*value/total:0;
              const start=offset;
              offset+=share;
              return share>0&&<circle key={fundKeys[index]} cx="60" cy="60" r="46" pathLength="100" fill="none"
                stroke={['#059669','#1d4ed8','#d97706'][index]} strokeWidth="14"
                strokeDasharray={share+' 100'} strokeDashoffset={-start} transform="rotate(-90 60 60)">
                <title>{fundsNames[fundKeys[index]]}</title>
              </circle>;
            })}
          </svg>
          <ul className="m-0 grid min-w-0 list-none gap-2 p-0">
            {fundKeys.map(kind=><li key={kind} className="grid gap-1">
              <div className="flex flex-wrap items-baseline justify-between gap-x-2 text-sm">
                <span>{fundsNames[kind]}</span><strong className="tabular-nums"><BidiText text={summary?amount(summary.three_funds.balances[kind]):'—'}/></strong>
              </div>
              {summary&&<div className="flex items-center gap-2">
                <Progress value={summary.three_funds.monthly_rates_pct[kind]}
                  className={kind==='emergency'?'h-1.5':kind==='savings'?'h-1.5 bg-blue-100 [&>div]:bg-blue-600':'h-1.5 bg-amber-100 [&>div]:bg-amber-600'}
                  aria-label={'سهم واریز ماهانهٔ '+fundsNames[kind]}/>
                <Badge variant="outline" className="shrink-0 rounded-full"><bdi dir="ltr">{pct(summary.three_funds.monthly_rates_pct[kind])}</bdi></Badge>
              </div>}
            </li>)}
          </ul>
        </div>
        {summary?.three_funds.emergency_progress_pct!=null&&<div className="mt-3 grid gap-1.5 rounded-xl border border-emerald-100 bg-emerald-50/65 p-2.5 text-sm text-emerald-900">
          <div className="flex flex-wrap items-center justify-between gap-1"><span>پوشش هدف صندوق اضطراری</span><bdi dir="ltr" className="font-semibold">{pct(summary.three_funds.emergency_progress_pct)}</bdi></div>
          <Progress value={summary.three_funds.emergency_progress_pct} aria-label="پوشش هدف صندوق اضطراری"/>
        </div>}
        {rules&&<p className="mb-0 mt-2 text-xs text-muted">با تکمیل صندوق اضطراری، سهم پس‌انداز از <bdi dir="ltr">{pct(rules.memar_savings_rate_initial_pct)}</bdi> به <bdi dir="ltr">{pct(rules.memar_savings_rate_post_emergency_pct)}</bdi> می‌رسد.</p>}
      </Card>
      <Card className="key-indicators rounded-2xl p-4">
        <CardTitle className="flex items-center gap-2"><Coins className="text-amber-700" size={19} aria-hidden="true" strokeWidth={1.85}/> شاخص‌های کلیدی</CardTitle>
        <dl className="m-0 mt-3 grid grid-cols-1 gap-2 text-sm sm:grid-cols-2 [&>div]:grid [&>div]:gap-1 [&>div]:rounded-xl [&>div]:border [&>div]:border-border [&>div]:bg-canvas/65 [&>div]:p-2.5 [&_dd]:m-0 [&_dd]:font-semibold [&_dd]:tabular-nums [&_dt]:text-muted">
          {indicators}
          <div><dt>ثروت خالص</dt><dd><BidiText text={summary?amount(summary.balance_sheet.net_worth):'—'}/></dd></div>
          <div><dt>ماندهٔ بدهی‌ها</dt><dd><BidiText text={summary?amount(summary.balance_sheet.debts_total):'—'}/></dd></div>
        </dl>
      </Card>
    </div>
    {error&&<p role="alert">{error}</p>}
    <Card className="my-3 rounded-2xl p-4">
      <div className="financial-card-heading"><CardTitle className="flex items-center gap-2"><FileStack className="text-primary" size={19} aria-hidden="true" strokeWidth={1.85}/> جزئیات بودجه و ترازنامه</CardTitle>
        <EditSection label="جزئیات بودجه و ترازنامه" disabled={!data} onClick={()=>open('balance')}/>
      </div>
      {summary?<details><summary>نمایش جزئیات</summary>
      <FundSummary funds={summary.three_funds} meta={stored?.funds_meta_json??{}}/>
    <dl className="coach-metrics">
      <div><dt>وجه نقد و صندوق‌ها</dt><dd><BidiText text={amount(summary.balance_sheet.cash_total)}/> + <BidiText text={amount(summary.balance_sheet.funds_total)}/></dd></div>
      <div><dt>دارایی‌ها</dt><dd><BidiText text={amount(summary.balance_sheet.assets_total)}/></dd></div>
      <div><dt>ماندهٔ بدهی‌ها</dt><dd><BidiText text={amount(summary.balance_sheet.debts_total)}/></dd></div>
      <div><dt>سهم دارایی‌های درآمدزا</dt><dd><bdi dir="ltr">{pct(summary.balance_sheet.income_generating_ratio_pct)}</bdi></dd></div>
      <div><dt>پوشش بیمهٔ دارایی‌ها</dt><dd><bdi dir="ltr">{pct(summary.balance_sheet.insured_assets_ratio_pct)}</bdi></dd></div>
    </dl>
    {(stored?.assets_json.length??0)>0&&<ul>{stored?.assets_json.map((asset,i)=><li key={i}>
      {asset.title} · {asset.is_income_generating?'درآمدزا':'غیردرآمدزا'} · {asset.is_insured?'✓ بیمه‌شده':'بدون پوشش'}
    </li>)}</ul>}
    {(stored?.debts_json.length??0)>0&&<div className="financial-debt-table"><table>
      <thead><tr><th>بدهی</th><th>مانده</th><th>قسط ماهانه</th><th>تاریخ تسویه</th></tr></thead>
      <tbody>{stored?.debts_json.map((debt,i)=><tr key={i}><th>{debt.title}</th>
        <td><BidiText text={amount(debt.balance)}/></td><td><BidiText text={amount(debt.monthly_installment)}/></td>
        <td><bdi dir="ltr">{debt.settlement_date??'—'}</bdi></td></tr>)}</tbody>
    </table></div>}
    <NeedsCircle budget={summary.budget_circle}/>
    </details>:<p>با ثبت اقلام، جزئیات این بخش نمایش داده می‌شود.</p>}
    </Card>
    <UnifiedModal ref={dialog} title={editing?sectionTitles[editing]:'ویرایش اعداد مالی'}>
    {form&&rules&&editing&&<><SectionGuideCard section="finance"/>
      <form className="coach-form" id={formId} onSubmit={event=>{event.preventDefault();void save();}}>
        <section inert={busy} className="coach-group focused-editor-fields">
          {editing==='cash'&&<>
          <div className="coach-fields">
            <MoneyField presets="monthly" label="درآمد ماهانه (تومان)" value={form.monthly_income}
              onChange={monthly_income=>change({monthly_income})} required/>
            <MoneyField presets="monthly" label="هزینهٔ ماهانه بدون اقساط (تومان)" value={form.monthly_expenses}
              onChange={monthly_expenses=>change({monthly_expenses})} required/>
            {form.debts_json.length===0?<MoneyField presets="monthly" label="اقساط ماهانه (تومان)" value={form.monthly_installments}
              onChange={monthly_installments=>change({monthly_installments})} required/>:
              form.debts_json.map((debt,index)=><MoneyField key={index} label={'قسط ماهانهٔ '+debt.title}
                value={debt.monthly_installment} required onChange={monthly_installment=>change({
                  debts_json:form.debts_json.map((item,i)=>i===index?{...item,monthly_installment}:item),
                })}/>)}
          </div>
          </>}
          {editing==='funds'&&<>
          <MonthsField label="هدف صندوق اضطراری (ماه)" min={rules.memar_emergency_months_min}
            max={rules.memar_emergency_months_max} required value={String(form.emergency_months_target)}
            onChange={value=>change({emergency_months_target:Number(value)})}/>
          <div className="coach-fields fund-editor">{fundKeys.map(kind=>{
            const key=fundAmounts[kind],meta=form.funds_meta_json[kind]??{};
            const update=(patch:Partial<FundData>)=>change({funds_meta_json:{...form.funds_meta_json,[kind]:{...meta,...patch}}});
            return <section className="fund-editor-item" key={kind}><h4>{fundsNames[kind]}</h4>
              <MoneyField label="موجودی فعلی (تومان)" value={form[key]} onChange={value=>change({[key]:value})} required/>
              <details><summary>جزئیات حساب بانکی</summary><div className="coach-fields"><Input label="نام بانک" value={meta.bank??''} onChange={bank=>update({bank})}/>
              <Input label="نام حساب" value={meta.account??''} onChange={account=>update({account})}/></div></details>
              {kind==='savings'&&<Area label="هدف‌های پس‌انداز (هر سطر یک هدف)"
                value={(meta.goals??[]).join('\n')} onChange={value=>update({goals:value.split('\n')})} limit={1500}/>}
            </section>;
          })}</div>
          </>}
          {editing==='balance'&&<>
          <section className="coach-group"><h4 className="coach-group-title">ردیف‌های بودجهٔ ماهانه</h4>
            <div className="coach-fields">{budgetFields.filter(key=>budgetRows.includes(key)).map(key=><div key={key} className="budget-edit-row">
              <MoneyField label={budgetLabels[key]} value={form[key]} onChange={value=>change({[key]:value})} required/>
              <Button variant="outline" aria-label={'حذف '+budgetLabels[key]} onClick={()=>{
                change({[key]:'0'});
                setBudgetRows(rows=>rows.filter(row=>row!==key));
              }}>حذف ردیف</Button>
            </div>)}</div>
            {budgetFields.some(key=>!budgetRows.includes(key))&&<label>افزودن ردیف بودجه
              <select value="" onChange={event=>{
                const key=event.target.value as BudgetField;
                if(key)setBudgetRows(rows=>[...rows,key]);
              }}>
                <option value="">انتخاب نوع ردیف…</option>
                {budgetFields.filter(key=>!budgetRows.includes(key)).map(key=><option key={key} value={key}>{budgetLabels[key]}</option>)}
              </select>
            </label>}
          </section>
          <Rows title="وجه نقد و حساب‌ها (جدا از صندوق‌ها)" values={form.cash_items_json}
            change={cash_items_json=>change({cash_items_json})} empty={{title:'',amount:''}} render={(row,update)=><>
              <Input label="عنوان" value={row.title} onChange={title=>update({...row,title})} required/>
              <MoneyField label="مبلغ به تومان" value={row.amount} onChange={amount=>update({...row,amount})} required/>
            </>}/>
          <Rows title="دارایی‌ها و سرمایه‌گذاری‌ها" values={form.assets_json} change={assets_json=>change({assets_json})}
            empty={emptyAsset} render={(row,update)=><>
              <Input label="عنوان" value={row.title} onChange={title=>update({...row,title})} required/>
              <MoneyField label="مبلغ به تومان" value={row.amount} onChange={amount=>update({...row,amount})} required/>
              <Input label="طبقهٔ دارایی" value={row.asset_class} onChange={asset_class=>update({...row,asset_class})} required/>
              <Check label="درآمدزا" value={row.is_income_generating} onChange={is_income_generating=>update({...row,is_income_generating})}/>
              <Check label="بیمه‌شده" value={row.is_insured} onChange={is_insured=>update({...row,is_insured})}/>
              <Area label="برنامهٔ پوشش ریسک" value={row.risk_insurance_plan}
                onChange={risk_insurance_plan=>update({...row,risk_insurance_plan})}/>
            </>}/>
          <Rows title="بدهی‌ها" values={form.debts_json} change={debts_json=>change({debts_json})}
            empty={emptyDebt} render={(row,update)=><>
              {(['title','lender','received_amount','finance_cost','balance','monthly_installment'] as const).map((key,i)=>
                i<2?<Input key={key} label={i===0?'عنوان':'قرض‌دهنده'}
                  value={row[key]} required={i===0} onChange={value=>update({...row,[key]:value})}/>:
                  <MoneyField key={key} label={['مبلغ دریافتی','هزینهٔ مالی','ماندهٔ بدهی','قسط ماهانه'][i-2]}
                    value={row[key]} required onChange={value=>update({...row,[key]:value})}/>)}
              <Input label="اقساط باقی‌مانده" type="number" value={String(row.remaining_installments)}
                onChange={value=>update({...row,remaining_installments:Number(value)})}/>
              <Input label="تاریخ تسویه" type="date" value={row.settlement_date??''}
                onChange={value=>update({...row,settlement_date:value||null})}/>
            </>}/>
          </>}
          <ModalActions><Button type="submit" form={formId} disabled={busy}>{busy?'در حال ثبت…':'ذخیرهٔ تغییرات'}</Button></ModalActions>
        </section>
      </form>
    {editError&&<p role="alert">{editError}</p>}
    </>}
    </UnifiedModal>
  </>;
}

function WorksheetFields({row,change}:{row:Editor;change:(value:Editor['payload_json'])=>void}){
  if(row.worksheet_type==='purchase_filter'){
    const p=row.payload_json as Purchase;
    return <>
      <Check label="واقعاً به آن نیاز دارم" value={p.really_need} onChange={really_need=>change({...p,really_need})}/>
      <Check label="همین حالا به آن نیاز دارم" value={p.need_now} onChange={need_now=>change({...p,need_now})}/>
      <Check label="جایگزین مناسب دارم" value={p.has_alternative} onChange={has_alternative=>change({...p,has_alternative})}/>
      <MoneyField presets="purchase" label="مبلغ خرید به تومان" required value={p.amount} onChange={amount=>change({...p,amount})}/>
      <Area label="یادداشت هزینه‌فرصت" value={p.opportunity_note} onChange={opportunity_note=>change({...p,opportunity_note})} limit={1000}/>
    </>;
  }
  if(row.worksheet_type==='investment_charter'){
    const p=row.payload_json as Charter;
    return <>
      {(['goal','strategy','risk_plan'] as const).map((key,i)=><Area key={key}
        label={['گام ۱ · هدف','گام ۲ · راهبرد','گام ۳ · برنامهٔ ریسک'][i]} limit={1500}
        value={p[key]} onChange={value=>change({...p,[key]:value})}/>)}
      <Area label="گام ۴ · اقدام‌ها (هر سطر یک اقدام)" limit={3000} value={p.actions.join('\n')}
        onChange={value=>change({...p,actions:value.split('\n')})}/>
    </>;
  }
  if(row.worksheet_type==='risk_insurance_checklist'){
    const p=row.payload_json as Risk;
    return <Rows title="دارایی‌های قابل بررسی" values={p.assets} empty={{title:'',is_insured:false,risk_insurance_plan:''}}
      change={assets=>change({assets})} render={(asset,update)=><>
        <Input label="عنوان دارایی" value={asset.title} required onChange={title=>update({...asset,title})}/>
        <Check label="بیمه‌شده" value={asset.is_insured} onChange={is_insured=>update({...asset,is_insured})}/>
        <Area label="برنامهٔ پوشش" value={asset.risk_insurance_plan}
          onChange={risk_insurance_plan=>update({...asset,risk_insurance_plan})}/>
      </>}/>;
  }
  return <Rows title="نگرش‌ها و تمرین‌ها" values={(row.payload_json as Beliefs).beliefs}
    empty={{belief:'',replacement:'',practice:''}} change={beliefs=>change({beliefs})} render={(item,update)=><>
      <Area label="باور فعلی" value={item.belief} onChange={belief=>update({...item,belief})}/>
      <Area label="نگرش جایگزین" value={item.replacement} onChange={replacement=>update({...item,replacement})}/>
      <Area label="تمرین رفتاری" value={item.practice} onChange={practice=>update({...item,practice})}/>
    </>}/>;
}

export function WorksheetPanel({csrf,only,onActions,rate,initialWorksheet}:{csrf:string;only?:Kind;onActions?:()=>void;rate?:number;initialWorksheet?:string}){
  const formId=useId();
  const dialog=useRef<HTMLDialogElement>(null);
  const [items,setItems]=useState<Worksheet[]>([]);
  const [row,setRow]=useState<Editor>(()=>fresh(only??'purchase_filter'));
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [dirty,setDirty]=useState(false);
  useEffect(()=>{
    if(only)return;
    const controller=new AbortController();
    void request<{items:Worksheet[]}>(csrf,'worksheets','GET',undefined,controller.signal)
      .then(data=>{
        if(controller.signal.aborted)return;
        setItems(data.items);
        if(initialWorksheet&&Object.hasOwn(labels,initialWorksheet)){
          const kind=initialWorksheet as Kind;
          open(data.items.find(item=>item.worksheet_type===kind)??fresh(kind));
        }
      }).catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));});
    return ()=>controller.abort();
  },[csrf,only,initialWorksheet]);
  function change(patch:Partial<Editor>){setRow(current=>({...current,...patch}));setDirty(true);setNotice('');}
  async function run(action:()=>Promise<void>){
    setBusy(true);setNotice('');setError('');
    try{await action();}
    catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  async function save(){
    let payload=row.payload_json;
    if(row.worksheet_type==='investment_charter'){
      const charter=payload as Charter;
      payload={...charter,actions:charter.actions.map(item=>item.trim()).filter(Boolean)};
    }
    const {item}=await request<{item:Worksheet}>(csrf,'worksheets'+(row.id?'/'+row.id:''),
      row.id?'PUT':'POST',{title:row.title,worksheet_type:row.worksheet_type,status:row.status,payload_json:payload});
    setRow(item);setItems(existing=>[item,...existing.filter(old=>old.id!==item.id)]);setDirty(false);
    setNotice('کاربرگ ذخیره شد.');
  }
  function open(editor:Editor){
    setRow({...editor,title:editor.title.replace(/معمار[\s\u200c]+عمارت/g,'مدیریت مالی')});
    setDirty(false);setNotice('');setError('');
    dialog.current?.showModal();
  }
  const summary=row.computed_summary_json;
  const content=<>
    <SectionGuideCard section={row.worksheet_type==='purchase_filter'?'purchase':'worksheet'}/>
    {!only&&items.some(item=>item.worksheet_type===row.worksheet_type)&&<label className="worksheet-picker">
      کاربرگ ذخیره‌شده
      <select value={row.id??''} disabled={busy} onChange={event=>{
        const item=items.find(value=>value.id===event.target.value);
        if(item){setRow({...item,title:item.title.replace(/معمار[\s\u200c]+عمارت/g,'مدیریت مالی')});setDirty(false);setNotice('');setError('');}
        else{setRow(fresh(row.worksheet_type));setDirty(false);setNotice('');setError('');}
      }}>
        <option value="">کاربرگ تازه</option>
        {items.filter(item=>item.worksheet_type===row.worksheet_type).map(item=><option key={item.id} value={item.id}>
          {item.title.replace(/معمار[\s\u200c]+عمارت/g,'مدیریت مالی')}
        </option>)}
      </select>
    </label>}
    {rate!==undefined&&!summary&&<p>نرخ سالانهٔ محاسبه · <bdi dir="ltr">{pct(rate)}</bdi></p>}
    <form className="coach-form" id={formId} onSubmit={event=>{event.preventDefault();void run(save);}}>
      <section className="coach-group" inert={busy}>
        <h4 className="coach-group-title">{labels[row.worksheet_type]}</h4>
        {!only&&<div className="coach-fields">
          <Input label="عنوان" required value={row.title} onChange={title=>change({title})}/>
          <label>وضعیت<select value={row.status} onChange={event=>change({status:event.target.value as Worksheet['status']})}>
            <option value="draft">پیش‌نویس</option><option value="active">فعال</option><option value="completed">تکمیل‌شده</option>
          </select></label>
        </div>}
        <WorksheetFields row={row} change={payload_json=>change({payload_json})}/>
        <ModalActions><Button type="submit" form={formId} disabled={busy}>{row.worksheet_type==='purchase_filter'?'محاسبه و ذخیرهٔ کاربرگ':'ذخیرهٔ کاربرگ'}</Button></ModalActions>
      </section>
    </form>
    {summary?.recommendation&&!dirty&&<div className="coach-result purchase-result">
      <h3>نتیجهٔ فیلتر · {recommendations[summary.recommendation]}</h3>
      <dl className="coach-metrics">{Object.entries(summary.opportunity_cost??{}).map(([year,cost])=><div key={year}>
        <dt>هزینه‌فرصت {currency.format(Number(year))} سال</dt><dd><BidiText text={amount(cost)}/></dd>
      </div>)}</dl>
    </div>}
    {row.id&&!dirty&&row.worksheet_type!=='purchase_filter'&&<div className="coach-form-footer">
      {['investment_charter','risk_insurance_checklist'].includes(row.worksheet_type)&&
        <Button disabled={busy} onClick={()=>void run(async ()=>{
          const data=await request<{items:unknown[]}>(csrf,'worksheets/'+row.id+'/to-actions','POST',{});
          onActions?.();setNotice(data.items.length?'آیتم‌ها در برنامهٔ اقدام ثبت شدند.':'اقدام قابل تبدیل وجود ندارد.');
        })}>تبدیل به اقدام ماهانه</Button>}
      <Button variant="outline" disabled={busy} onClick={()=>void run(async ()=>{
        const result=await request<{case_code:string}>(csrf,'reviews/request','POST',{source_type:'worksheet',source_id:row.id});
        setNotice('پروندهٔ بررسی '+result.case_code+' ثبت شد.');
      })}>ارسال به کارتابل متخصص</Button>
    </div>}
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert">{error}</p>}
  </>;
  return <div dir="rtl">
    {only?<Button variant="outline" onClick={()=>open(row)}>باز کردن {labels[only]}</Button>:<>
      <h3 className="mb-3 flex items-center gap-2 font-semibold"><FileStack size={20} className="text-primary" aria-hidden="true" strokeWidth={1.85}/> کاربرگ‌های عملیاتی مدیریت مالی</h3>
      <div className="worksheet-grid grid gap-3 md:grid-cols-2">
        {(Object.keys(labels) as Kind[]).map(kind=>{
          const saved=items.find(item=>item.worksheet_type===kind);
          const {icon:Glyph,tone,description}=worksheetInfo[kind];
          return <Card asChild className="flex flex-col gap-3 rounded-2xl p-4" key={kind}>
            <article>
              <div className="flex items-center justify-between gap-2">
                <span className={'grid size-10 place-items-center rounded-xl '+tone}><Glyph size={20} strokeWidth={1.85} aria-hidden="true"/></span>
                {saved&&<Badge variant={saved.status==='completed'?'success':'outline'} className="rounded-full">
                  {saved.status==='completed'?'تکمیل‌شده':saved.status==='active'?'فعال':'پیش‌نویس'}
                </Badge>}
              </div>
              <div className="grid flex-1 gap-1">
                <CardTitle>{labels[kind]}</CardTitle>
                <p className="m-0 text-sm text-muted">{description}</p>
              </div>
              <Button variant="outline" className="self-start" onClick={()=>open(saved??fresh(kind))}>
                باز کردن کاربرگ <ArrowLeft strokeWidth={1.85} aria-hidden="true"/>
              </Button>
            </article>
          </Card>;
        })}
      </div>
    </>}
    <UnifiedModal ref={dialog} title={labels[row.worksheet_type]}>{content}</UnifiedModal>
  </div>;
}

type MemarCard=Extract<ChatUiCard,{kind:'purchase_filter_card'|'three_funds_card'|'investment_charter_card'}>;

export function MemarChatCard({card,csrf,onProfile}:{card:MemarCard;csrf?:string;onProfile?:()=>void}){
  const [status,setStatus]=useState<'idle'|'busy'|'saved'|'error'>('idle');
  if(card.kind==='purchase_filter_card')return csrf?<WorksheetPanel csrf={csrf} only="purchase_filter" rate={card.annual_rate_pct}/>:null;
  if(card.kind==='investment_charter_card')return csrf?<WorksheetPanel csrf={csrf} only="investment_charter"/>:null;
  async function save(){
    if(!csrf||card.kind!=='three_funds_card')return;
    setStatus('busy');
    try{
      await request(csrf,'worksheets','POST',{worksheet_type:'money_beliefs',title:'تمرین پس‌انداز و سه صندوق',
        payload_json:{beliefs:[{belief:'پس‌انداز فقط از ماندهٔ آخر ماه است.',
          replacement:'سهم صندوق‌ها را هنگام دریافت درآمد کنار می‌گذارم.',
          practice:card.rates_pct?'در دریافت بعدی سهم پس‌انداز '+pct(card.rates_pct.savings)+' را کنار بگذارم.':
            'مانده و هدف صندوق اضطراری را ثبت کنم.'}]}});
      setStatus('saved');
    }catch{setStatus('error');}
  }
  return <section dir="rtl" className="coach-result">
    <h3>سه صندوق مالی</h3>
    {card.rates_pct?<><p>پیشرفت اضطراری · <bdi dir="ltr">{pct(card.progress_pct)}</bdi></p>
      {card.progress_pct!==null&&<ShellProgress label="پیشرفت صندوق" value={card.progress_pct}/>}
      {card.is_emergency_complete&&<strong>ارتقای خودکار پس‌انداز به <bdi dir="ltr">{pct(card.rates_pct.savings)}</bdi></strong>}
      <dl className="coach-metrics">{fundKeys.map(key=><div key={key}><dt>{fundsNames[key]}</dt>
        <dd><bdi dir="ltr">{pct(card.rates_pct?.[key])}</bdi></dd></div>)}</dl>
    </>:<p>برای دیدن سهم صندوق‌ها، مبالغ وضعیت مالی را ثبت کنید.</p>}
    <div className="chat-card-actions">
      {onProfile&&<button type="button" className="secondary" onClick={onProfile}>وضعیت مالی من</button>}
      {csrf&&<button type="button" className="primary" disabled={status==='busy'||status==='saved'} onClick={()=>void save()}>
        {status==='saved'?'تمرین ذخیره شد':'ذخیرهٔ تمرین پس‌انداز در کاربرگ'}
      </button>}
    </div>
    {status==='error'&&<p role="alert">ذخیره انجام نشد.</p>}
  </section>;
}
