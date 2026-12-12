'use client';

import {useEffect,useState} from 'react';
import type {ChatUiCard} from '../history/client';

const labels={
  purchase_filter:'فیلتر خرید و هزینه‌فرصت',investment_charter:'منشور و ۴ گام سرمایه‌گذاری',
  risk_insurance_checklist:'پوشش ریسک و بیمهٔ دارایی‌ها',money_beliefs:'اصلاح نگرش‌های نادرست دربارهٔ پول',
} as const;
type Kind=keyof typeof labels;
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
const amount=(value:string)=>currency.format(BigInt(value))+' تومان';
const pct=(value:number|null|undefined)=>value==null?'—':percent.format(value)+'٪';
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
  if(!response.ok)throw new Error(typeof data?.detail==='string'?data.detail:
    response.status===403?'دسترسی به این بخش مجاز نیست.':'دریافت یا ذخیرهٔ اطلاعات انجام نشد.');
  return data as T;
}

function Input({label,value,onChange,required=false,type='text'}:{
  label:string;value:string;onChange:(value:string)=>void;required?:boolean;type?:'text'|'date'|'number';
}){
  return <label>{label}<input type={type} required={required} value={value}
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
      <progress value={funds.emergency_progress_pct??0} max={100} style={{width:'100%'}}/>
      <bdi>{pct(funds.emergency_progress_pct)} · {amount(funds.emergency_target)}</bdi>
    </label>
    {funds.is_emergency_complete&&<p><strong>ارتقای خودکار پس‌انداز به {pct(funds.monthly_rates_pct.savings)}</strong></p>}
    <dl className="coach-metrics">{fundKeys.map(kind=><div key={kind}><dt>{fundsNames[kind]}</dt>
      <dd><bdi>{amount(funds.balances[kind])}</bdi></dd>
      {meta[kind]?.bank&&<dd>{meta[kind]?.bank}</dd>}
      <dd>واریز پیشنهادی ماهانه · <bdi>{pct(funds.monthly_rates_pct[kind])} · {amount(funds.monthly_contributions[kind])}</bdi></dd>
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
      از درآمد <bdi>{pct(budget.shares_of_income_pct[key])}</bdi> ·
      از هزینهٔ ماهانه <bdi>{pct(budget.shares_of_expenses_pct[key])}</bdi></li>)}</ul>
    <p role={budget.is_over_housing_debt_cap?'alert':undefined}
      style={budget.is_over_housing_debt_cap?{background:'#fef2f2',color:'#991b1b',padding:10,borderRadius:8}:undefined}>
      اجاره و اقساط · <bdi>{pct(budget.housing_debt_ratio_pct)}</bdi> از درآمد
      {budget.is_over_housing_debt_cap&&<>، بالاتر از سقف <bdi>{pct(budget.housing_debt_cap_pct)}</bdi>.</>}
    </p>
  </section>;
}

function Rows<T,>({title,values,change,empty,render}:{title:string;values:T[];change:(rows:T[])=>void;
  empty:T;render:(row:T,change:(row:T)=>void)=>React.ReactNode}){
  return <fieldset><legend>{title}</legend>
    {values.map((row,index)=><div key={index} className="coach-fields">
      {render(row,next=>change(values.map((item,i)=>i===index?next:item)))}
      <button type="button" className="secondary" onClick={()=>change(values.filter((_,i)=>i!==index))}>حذف ردیف</button>
    </div>)}
    <button type="button" className="secondary" disabled={values.length>=50}
      onClick={()=>change([...values,empty])}>افزودن ردیف</button>
  </fieldset>;
}

export function MemarProfile({csrf,refresh,onSave}:{csrf:string;refresh:number;onSave:()=>void}){
  const [data,setData]=useState<ProfileResponse>();
  const [form,setForm]=useState<FinancialForm>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    void request<ProfileResponse>(csrf,'profile/memar-summary','GET',undefined,controller.signal)
      .then(result=>{setData(result);setForm(result.profile??undefined);setError('');})
      .catch(cause=>{if(!controller.signal.aborted)setError(cause.message);});
    return ()=>controller.abort();
  },[csrf,refresh]);
  if(!form||!data?.summary)return error?<p role="alert">{error}</p>:null;
  const {summary,rules}=data;
  function change(patch:Partial<FinancialForm>){setForm(current=>current?{...current,...patch}:current);setNotice('');}
  async function save(){
    if(!form)return;
    setBusy(true);setError('');setNotice('');
    try{
      const funds_meta_json=Object.fromEntries(Object.entries(form.funds_meta_json).map(([key,meta])=>
        [key,{...meta,...(meta.goals?{goals:meta.goals.map(goal=>goal.trim()).filter(Boolean)}:{})}]));
      const changed=await request<ProfileResponse>(csrf,'profile/memar-summary','PUT',{...form,funds_meta_json});
      setData(changed);setForm(changed.profile??undefined);setNotice('جزئیات مالی ذخیره شد.');onSave();
    }catch(cause){setError(cause instanceof Error?cause.message:'ذخیره انجام نشد.');}
    finally{setBusy(false);}
  }
  return <section dir="rtl">
    <FundSummary funds={summary.three_funds} meta={data.profile?.funds_meta_json??{}}/>
    <h3>ترازنامه و ثروت خالص</h3>
    <dl className="coach-metrics">
      <div><dt>ثروت خالص</dt><dd><bdi>{amount(summary.balance_sheet.net_worth)}</bdi></dd></div>
      <div><dt>وجه نقد و صندوق‌ها</dt><dd><bdi>{amount(summary.balance_sheet.cash_total)} + {amount(summary.balance_sheet.funds_total)}</bdi></dd></div>
      <div><dt>دارایی‌ها</dt><dd><bdi>{amount(summary.balance_sheet.assets_total)}</bdi></dd></div>
      <div><dt>ماندهٔ بدهی‌ها</dt><dd><bdi>{amount(summary.balance_sheet.debts_total)}</bdi></dd></div>
      <div><dt>سهم دارایی‌های درآمدزا</dt><dd><bdi>{pct(summary.balance_sheet.income_generating_ratio_pct)}</bdi></dd></div>
      <div><dt>پوشش بیمهٔ دارایی‌ها</dt><dd><bdi>{pct(summary.balance_sheet.insured_assets_ratio_pct)}</bdi></dd></div>
    </dl>
    {(data.profile?.assets_json.length??0)>0&&<ul>{data.profile?.assets_json.map((asset,i)=><li key={i}>
      {asset.title} · {asset.is_income_generating?'درآمدزا':'غیردرآمدزا'} · {asset.is_insured?'✓ بیمه‌شده':'بدون پوشش'}
    </li>)}</ul>}
    {(data.profile?.debts_json.length??0)>0&&<div className="coach-admin-table"><table>
      <thead><tr><th>بدهی</th><th>مانده</th><th>قسط ماهانه</th><th>تاریخ تسویه</th></tr></thead>
      <tbody>{data.profile?.debts_json.map((debt,i)=><tr key={i}><th>{debt.title}</th>
        <td><bdi>{amount(debt.balance)}</bdi></td><td><bdi>{amount(debt.monthly_installment)}</bdi></td>
        <td><bdi>{debt.settlement_date??'—'}</bdi></td></tr>)}</tbody>
    </table></div>}
    <NeedsCircle budget={summary.budget_circle}/>
    <details><summary>ویرایش صندوق‌ها، مخارج و ترازنامه</summary>
      <form className="coach-form" onSubmit={event=>{event.preventDefault();void save();}}>
        <fieldset disabled={busy}>
          <legend>صندوق‌ها</legend>
          <label>هدف صندوق اضطراری (ماه)<input type="number" min={rules.memar_emergency_months_min}
            max={rules.memar_emergency_months_max} required value={form.emergency_months_target}
            onChange={event=>change({emergency_months_target:Number(event.target.value)})}/></label>
          {fundKeys.map(kind=>{
            const key=fundAmounts[kind],meta=form.funds_meta_json[kind]??{};
            const update=(patch:Partial<FundData>)=>change({funds_meta_json:{...form.funds_meta_json,[kind]:{...meta,...patch}}});
            return <fieldset key={kind}><legend>{fundsNames[kind]}</legend><div className="coach-fields">
              <Input label="مانده به تومان" value={form[key]} onChange={value=>change({[key]:value})} required/>
              <Input label="نام بانک" value={meta.bank??''} onChange={bank=>update({bank})}/>
              <Input label="نام حساب" value={meta.account??''} onChange={account=>update({account})}/>
              {kind==='savings'&&<Area label="هدف‌های پس‌انداز (هر سطر یک هدف)"
                value={(meta.goals??[]).join('\n')} onChange={value=>update({goals:value.split('\n')})} limit={1500}/>}
            </div></fieldset>;
          })}
          <div className="coach-fields">
            {(['monthly_needs_amount','monthly_wants_amount','monthly_housing_rent'] as const).map((field,index)=>
              <Input key={field} label={['نیاز ماهانه','خواستهٔ ماهانه','اجارهٔ ماهانه'][index]}
                value={form[field]} onChange={value=>change({[field]:value})} required/>)}
          </div>
          <Rows title="وجه نقد و حساب‌ها (جدا از صندوق‌ها)" values={form.cash_items_json}
            change={cash_items_json=>change({cash_items_json})} empty={{title:'',amount:''}} render={(row,update)=><>
              <Input label="عنوان" value={row.title} onChange={title=>update({...row,title})} required/>
              <Input label="مبلغ به تومان" value={row.amount} onChange={amount=>update({...row,amount})} required/>
            </>}/>
          <Rows title="دارایی‌ها و سرمایه‌گذاری‌ها" values={form.assets_json} change={assets_json=>change({assets_json})}
            empty={emptyAsset} render={(row,update)=><>
              <Input label="عنوان" value={row.title} onChange={title=>update({...row,title})} required/>
              <Input label="مبلغ به تومان" value={row.amount} onChange={amount=>update({...row,amount})} required/>
              <Input label="طبقهٔ دارایی" value={row.asset_class} onChange={asset_class=>update({...row,asset_class})} required/>
              <Check label="درآمدزا" value={row.is_income_generating} onChange={is_income_generating=>update({...row,is_income_generating})}/>
              <Check label="بیمه‌شده" value={row.is_insured} onChange={is_insured=>update({...row,is_insured})}/>
              <Area label="برنامهٔ پوشش ریسک" value={row.risk_insurance_plan}
                onChange={risk_insurance_plan=>update({...row,risk_insurance_plan})}/>
            </>}/>
          <Rows title="بدهی‌ها" values={form.debts_json} change={debts_json=>change({debts_json})}
            empty={emptyDebt} render={(row,update)=><>
              {(['title','lender','received_amount','finance_cost','balance','monthly_installment'] as const).map((key,i)=>
                <Input key={key} label={['عنوان','قرض‌دهنده','مبلغ دریافتی','هزینهٔ مالی','ماندهٔ بدهی','قسط ماهانه'][i]}
                  value={row[key]} required={i!==1} onChange={value=>update({...row,[key]:value})}/>)}
              <Input label="اقساط باقی‌مانده" type="number" value={String(row.remaining_installments)}
                onChange={value=>update({...row,remaining_installments:Number(value)})}/>
              <Input label="تاریخ تسویه" type="date" value={row.settlement_date??''}
                onChange={value=>update({...row,settlement_date:value||null})}/>
            </>}/>
          <button type="submit">ذخیرهٔ جزئیات مالی</button>
        </fieldset>
      </form>
    </details>
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert">{error}</p>}
  </section>;
}

function WorksheetFields({row,change}:{row:Editor;change:(value:Editor['payload_json'])=>void}){
  if(row.worksheet_type==='purchase_filter'){
    const p=row.payload_json as Purchase;
    return <>
      <Check label="واقعاً به آن نیاز دارم" value={p.really_need} onChange={really_need=>change({...p,really_need})}/>
      <Check label="همین حالا به آن نیاز دارم" value={p.need_now} onChange={need_now=>change({...p,need_now})}/>
      <Check label="جایگزین مناسب دارم" value={p.has_alternative} onChange={has_alternative=>change({...p,has_alternative})}/>
      <Input label="مبلغ خرید به تومان" required value={p.amount} onChange={amount=>change({...p,amount})}/>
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

export function WorksheetPanel({csrf,only,onActions,rate}:{csrf:string;only?:Kind;onActions?:()=>void;rate?:number}){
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
      .then(data=>setItems(data.items)).catch(cause=>{if(!controller.signal.aborted)setError(cause.message);});
    return ()=>controller.abort();
  },[csrf,only]);
  function change(patch:Partial<Editor>){setRow(current=>({...current,...patch}));setDirty(true);setNotice('');}
  async function run(action:()=>Promise<void>){
    setBusy(true);setNotice('');setError('');
    try{await action();}
    catch(cause){setError(cause instanceof Error?cause.message:'عملیات انجام نشد.');}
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
  const summary=row.computed_summary_json;
  return <section dir="rtl">
    <h3>{only?labels[only]:'کاربرگ‌های عملیاتی معمار عمارت'}</h3>
    {!only&&<div className="coach-fields">
      <label>نوع کاربرگ تازه<select value={row.worksheet_type} disabled={busy} onChange={event=>{
        setRow(fresh(event.target.value as Kind));setDirty(false);setNotice('');setError('');
      }}>{Object.entries(labels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
      <button type="button" className="secondary" disabled={busy} onClick={()=>{setRow(fresh(row.worksheet_type));setDirty(false);}}>کاربرگ تازه</button>
      {items.length>0&&<label>کاربرگ‌های ذخیره‌شده<select value={row.id??''} disabled={busy}
        onChange={event=>{
          const item=items.find(value=>value.id===event.target.value);
          if(item){setRow(item);setDirty(false);setNotice('');setError('');}
        }}>
        <option value="" disabled>انتخاب کاربرگ</option>
        {items.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}
      </select></label>}
    </div>}
    {rate!==undefined&&!summary&&<p>نرخ سالانهٔ محاسبه · <bdi>{pct(rate)}</bdi></p>}
    <form className="coach-form" onSubmit={event=>{event.preventDefault();void run(save);}}>
      <fieldset disabled={busy}>
        <legend>{labels[row.worksheet_type]}</legend>
        {!only&&<div className="coach-fields">
          <Input label="عنوان" required value={row.title} onChange={title=>change({title})}/>
          <label>وضعیت<select value={row.status} onChange={event=>change({status:event.target.value as Worksheet['status']})}>
            <option value="draft">پیش‌نویس</option><option value="active">فعال</option><option value="completed">تکمیل‌شده</option>
          </select></label>
        </div>}
        <WorksheetFields row={row} change={payload_json=>change({payload_json})}/>
        <button type="submit">{row.worksheet_type==='purchase_filter'?'محاسبه و ذخیرهٔ کاربرگ':'ذخیرهٔ کاربرگ'}</button>
      </fieldset>
    </form>
    {summary?.recommendation&&!dirty&&<div className="coach-result">
      <strong>نتیجهٔ فیلتر · {recommendations[summary.recommendation]}</strong>
      <dl className="coach-metrics">{Object.entries(summary.opportunity_cost??{}).map(([year,cost])=><div key={year}>
        <dt>هزینه‌فرصت {currency.format(Number(year))} سال</dt><dd><bdi>{amount(cost)}</bdi></dd>
      </div>)}</dl>
    </div>}
    {row.id&&!dirty&&<div className="coach-form-footer">
      {['investment_charter','risk_insurance_checklist'].includes(row.worksheet_type)&&
        <button type="button" disabled={busy} onClick={()=>void run(async ()=>{
          const data=await request<{items:unknown[]}>(csrf,'worksheets/'+row.id+'/to-actions','POST',{});
          onActions?.();setNotice(data.items.length?'آیتم‌ها در برنامهٔ اقدام ثبت شدند.':'اقدام قابل تبدیل وجود ندارد.');
        })}>تبدیل به اقدام ماهانه</button>}
      <button type="button" className="secondary" disabled={busy} onClick={()=>void run(async ()=>{
        const result=await request<{case_code:string}>(csrf,'reviews/request','POST',{source_type:'worksheet',source_id:row.id});
        setNotice('پروندهٔ بررسی '+result.case_code+' ثبت شد.');
      })}>ارسال به کارتابل متخصص</button>
    </div>}
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert">{error}</p>}
  </section>;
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
    {card.rates_pct?<><p>پیشرفت اضطراری · <bdi>{pct(card.progress_pct)}</bdi></p>
      {card.progress_pct!==null&&<progress value={card.progress_pct} max={100}/>}
      {card.is_emergency_complete&&<strong>ارتقای خودکار پس‌انداز به {pct(card.rates_pct.savings)}</strong>}
      <dl className="coach-metrics">{fundKeys.map(key=><div key={key}><dt>{fundsNames[key]}</dt>
        <dd><bdi>{pct(card.rates_pct?.[key])}</bdi></dd></div>)}</dl>
    </>:<p>برای دیدن سهم صندوق‌ها، مبالغ وضعیت مالی را ثبت کنید.</p>}
    {onProfile&&<button type="button" className="secondary" onClick={onProfile}>وضعیت مالی من</button>}
    {csrf&&<button type="button" disabled={status==='busy'||status==='saved'} onClick={()=>void save()}>
      {status==='saved'?'تمرین ذخیره شد':'ذخیرهٔ تمرین پس‌انداز در کاربرگ'}
    </button>}
    {status==='error'&&<p role="alert">ذخیره انجام نشد.</p>}
  </section>;
}
