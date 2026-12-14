'use client';

import {FormError,persianError} from './persian-errors';

import {useEffect,useId,useRef,useState} from 'react';
import {ModalActions} from './unified-modal';
import {MoneyField,MonthsField} from './money-field';

const targets={financial_snapshot:'وضعیت مالی و سه صندوق',worksheet:'کاربرگ',
  specialist_review:'بررسی ناشناس متخصص',chat_context:'افزودن به گفت‌وگو'} as const;
type Target=keyof typeof targets;
const statuses={uploaded:'بارگذاری‌شده',staged:'در انتظار تأیید',confirmed:'ثبت‌شده',discarded:'ردشده',failed:'ناموفق'} as const;
const methods={deterministic_excel:'استخراج قطعی اکسل',deterministic_csv:'استخراج قطعی CSV',
  pdf_text:'استخراج متن PDF',vision_llm:'استخراج بینایی',manual_fallback:'ورود دستی'} as const;
const monetary={
  monthly_income:'درآمد ماهانه',monthly_expenses:'هزینهٔ ماهانه',monthly_installments:'اقساط ماهانه',
  monthly_housing_rent:'اجارهٔ ماهانه',monthly_needs_amount:'هزینهٔ نیازها',monthly_wants_amount:'هزینهٔ خواسته‌ها',
  emergency_fund_balance:'ماندهٔ صندوق اضطراری',savings_fund_balance:'ماندهٔ صندوق پس‌انداز',
  giving_fund_balance:'ماندهٔ صندوق یاری دیگران',emergency_months_target:'هدف صندوق اضطراری (ماه)',
} as const;
const nestedGroups={cash_items_json:'وجه نقد و حساب‌ها',assets_json:'دارایی‌ها',debts_json:'بدهی‌ها'} as const;
type Group=keyof typeof nestedGroups;
type Cell=string|number|boolean|null;
type RecordRow=Record<string,Cell>;
type Transaction={date:string;description:string;amount:string;type:'income'|'expense';category:string};
type Payload={profile:Record<string,unknown>;transactions:Transaction[];
  worksheet?:{worksheet_type:string;title:string;payload_json:unknown;status?:string}};
type Document={id:string;original_filename:string;status:keyof typeof statuses;exif_stripped:boolean;
  extraction_method:keyof typeof methods;source_kind:string;size_bytes:number};
type Draft={id:string;target_type:Target;revision:number;status:keyof typeof statuses;
  extracted_payload_json:Payload;edited_payload_json:Payload|null;warnings_json:string[];
  committed_ref_json:{case_code?:string;confirmed_draft_id?:string}|null};
type Detail={document:Document;draft:Draft|null};
const worksheetTemplates={
  purchase_filter:{really_need:false,need_now:false,has_alternative:false,amount:'0',opportunity_note:''},
  investment_charter:{goal:'',strategy:'',risk_plan:'',actions:[]},
  risk_insurance_checklist:{assets:[]},money_beliefs:{beliefs:[]},
};
const worksheetLabels={purchase_filter:'فیلتر خرید',investment_charter:'منشور سرمایه‌گذاری',
  risk_insurance_checklist:'پوشش ریسک و بیمه',money_beliefs:'نگرش مالی'};
const rowFields:Record<string,string>={title:'عنوان',amount:'مبلغ',asset_class:'نوع دارایی',is_income_generating:'درآمدزا',
  is_insured:'بیمه‌شده',risk_insurance_plan:'برنامهٔ پوشش',lender:'قرض‌دهنده',received_amount:'مبلغ دریافتی',
  finance_cost:'هزینهٔ مالی',balance:'مانده',monthly_installment:'قسط ماهانه',remaining_installments:'اقساط باقی‌مانده',
  settlement_date:'تاریخ تسویه'};
const newRow:Record<Group,RecordRow>={
  cash_items_json:{title:'',amount:'0'},
  assets_json:{title:'',amount:'0',asset_class:'',is_income_generating:false,is_insured:false,risk_insurance_plan:''},
  debts_json:{title:'',lender:'',received_amount:'0',finance_cost:'0',balance:'0',monthly_installment:'0',
    remaining_installments:0,settlement_date:null},
};
const TX_FIELDS={date:'تاریخ',description:'شرح',amount:'مبلغ',type:'نوع',category:'دسته'} as const;

async function request<T>(csrf:string,path:string,method='GET',body?:unknown,signal?:AbortSignal):Promise<T>{
  const form=body instanceof FormData;
  const response=await fetch('/api/history/documents'+path,{method,signal,credentials:'same-origin',cache:'no-store',
    headers:method==='GET'?undefined:{'X-CSRF-Token':csrf,...(body===undefined||form?{}:{'Content-Type':'application/json'})},
    body:body===undefined?undefined:form?body:JSON.stringify(body)});
  const data=await response.json().catch(()=>null);
  if(!response.ok)throw new FormError(response.status);
  return data as T;
}

function RowEditor({group,rows,change}:{group:Group;rows:RecordRow[];change:(rows:RecordRow[])=>void}){
  return <section className="coach-group"><h4 className="coach-group-title">{nestedGroups[group]}</h4>
    {rows.map((row,index)=><div className="coach-fields" key={index}>
      {Object.keys(newRow[group]).map(key=>{
        const value=String(row[key]??'');
        const update=(next:Cell)=>change(rows.map((item,i)=>i===index?{...item,[key]:next}:item));
        if(['amount','received_amount','finance_cost','balance','monthly_installment'].includes(key)){
          return <MoneyField key={key} label={rowFields[key]} value={value} onChange={update}/>;
        }
        return <label key={key}>{rowFields[key]}
          {typeof row[key]==='boolean'?<input type="checkbox" checked={row[key]}
            onChange={event=>update(event.target.checked)}/>:
            <input value={value} type={key==='settlement_date'?'date':'text'}
              onChange={event=>update(key==='remaining_installments'?Number(event.target.value):event.target.value)}/>}
        </label>;
      })}
      <button type="button" className="secondary" onClick={()=>change(rows.filter((_,i)=>i!==index))}>حذف ردیف</button>
    </div>)}
    <button type="button" className="secondary" disabled={rows.length>=50} onClick={()=>change([...rows,newRow[group]])}>افزودن ردیف</button>
  </section>;
}

export function DocumentPanel({csrf,onApplied}:{csrf:string;onApplied?:()=>void}){
  const uploadId=useId(),confirmId=useId();
  const [items,setItems]=useState<Document[]>([]);
  const [detail,setDetail]=useState<Detail>();
  const [file,setFile]=useState<File|null>(null);
  const [target,setTarget]=useState<Target>('financial_snapshot');
  const [draftTarget,setDraftTarget]=useState<Target>('financial_snapshot');
  const [draft,setDraft]=useState<Payload>();
  const [worksheetType,setWorksheetType]=useState<keyof typeof worksheetTemplates>('purchase_filter');
  const [worksheetTitle,setWorksheetTitle]=useState(worksheetLabels.purchase_filter as string);
  const [worksheetJson,setWorksheetJson]=useState(JSON.stringify(worksheetTemplates.purchase_filter,null,2));
  const [fundsJson,setFundsJson]=useState('{}');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [removeId,setRemoveId]=useState('');
  const chooser=useRef<HTMLInputElement>(null);

  useEffect(()=>{
    const controller=new AbortController();
    void request<{items:Document[]}>(csrf,'','GET',undefined,controller.signal).then(result=>setItems(result.items))
      .catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));});
    return ()=>controller.abort();
  },[csrf]);

  function show(next:Detail){
    setDetail(next);
    if(!next.draft){setDraft(undefined);return;}
    const source=next.draft.edited_payload_json??next.draft.extracted_payload_json;
    setDraft(source);setDraftTarget(next.draft.target_type);
    const kind=(source.worksheet?.worksheet_type??'purchase_filter') as keyof typeof worksheetTemplates;
    setWorksheetType(kind);setWorksheetTitle(source.worksheet?.title??worksheetLabels[kind]);
    setWorksheetJson(JSON.stringify(source.worksheet?.payload_json??worksheetTemplates[kind],null,2));
    setFundsJson(JSON.stringify(source.profile.funds_meta_json??{},null,2));
  }

  async function run(action:()=>Promise<void>){
    setBusy(true);setError('');setNotice('');
    try{await action();}
    catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  async function upload(){
    if(!file)return;
    const body=new FormData();body.set('file',file);body.set('target_type',target);
    const value=await request<Detail>(csrf,'/upload','POST',body);
    setItems(old=>[value.document,...old]);show(value);setFile(null);
    if(chooser.current)chooser.current.value='';
    setNotice('پیش‌نویس آمادهٔ بازبینی است.');
  }
  async function savePreview(){
    if(!detail?.draft||!draft)return;
    let funds,worksheet;
    try{
      funds=JSON.parse(fundsJson);
      if(!funds||typeof funds!=='object'||Array.isArray(funds))throw new Error('invalid funds');
      if(draftTarget==='worksheet')worksheet={worksheet_type:worksheetType,title:worksheetTitle,
        payload_json:JSON.parse(worksheetJson),status:'draft'};
    }catch{throw new Error('ساختار JSON صندوق‌ها یا کاربرگ معتبر نیست.');}
    const profile={...draft.profile};
    if('funds_meta_json' in profile||Object.keys(funds).length)profile.funds_meta_json=funds;
    const saved=await request<{draft:Draft}>(csrf,'/drafts/'+detail.draft.id,'PUT',{
      revision:detail.draft.revision,target_type:draftTarget,payload:{profile,
        transactions:draft.transactions,...(worksheet?{worksheet}:{})}});
    show({...detail,draft:saved.draft});
    setNotice('پیش‌نمایش به‌روز شد.');
  }

  async function finalize(confirm:boolean){
    if(!detail?.draft||!draft)return;
    const path='/drafts/'+detail.draft.id;
    const revision=detail.draft.revision;
    const result=await request<{draft:Draft}>(csrf,path+(confirm?'/confirm':'/discard'),'POST',{revision});
    const document={...detail.document,status:result.draft.status};
    show({document,draft:result.draft});
    setItems(old=>old.map(item=>item.id===document.id?document:item));
    if(confirm)onApplied?.();
    setNotice(confirm?'سند ثبت شد.'+(result.draft.committed_ref_json?.case_code?' شمارهٔ پرونده '+result.draft.committed_ref_json.case_code:''):
      'پیش‌نویس رد شد.');
  }
  const editing=detail?.draft?.status==='staged';
  const savedPayload=detail?.draft?.edited_payload_json??detail?.draft?.extracted_payload_json;
  const changed=editing&&(draft!==savedPayload||draftTarget!==detail?.draft?.target_type||
    fundsJson!==JSON.stringify(savedPayload?.profile.funds_meta_json??{},null,2)||
    draftTarget==='worksheet'&&(!savedPayload?.worksheet||savedPayload.worksheet.worksheet_type!==worksheetType||
      savedPayload.worksheet.title!==worksheetTitle||worksheetJson!==JSON.stringify(savedPayload.worksheet.payload_json,null,2)));

  const purchase=worksheetTemplates.purchase_filter;
  let purchaseValues=purchase;
  if(draftTarget==='worksheet'&&worksheetType==='purchase_filter'){
    try{purchaseValues={...purchase,...JSON.parse(worksheetJson)};}catch{/* Show editable defaults. */}
  }
  function changePurchase(patch:Partial<typeof purchase>){
    setWorksheetJson(JSON.stringify({...purchaseValues,...patch},null,2));
  }
  const displayName=(doc:Document)=>doc.original_filename;
  return <section id="document-ingestion" dir="rtl" aria-label="بارگذاری اسناد و اکسل">
    <h3>بارگذاری اسناد و اکسل (ورود هوشمند با پیش‌نمایش)</h3>
    <form className="coach-form" id={uploadId} onSubmit={event=>{event.preventDefault();void run(upload);}}>
      <div onDragOver={event=>event.preventDefault()} onDrop={event=>{
        event.preventDefault();if(!busy)setFile(event.dataTransfer.files[0]??null);
      }} style={{border:'1px dashed #64748b',borderRadius:8,padding:12}}>
        <label>انتخاب یا کشیدن فایل<input ref={chooser} type="file" accept=".xlsx,.csv,.png,.jpg,.jpeg,.webp,.pdf"
          disabled={busy} onChange={event=>setFile(event.target.files?.[0]??null)}/></label>
        {file&&<p><bdi>{file.name}</bdi></p>}
      </div>
      <label>هدف ثبت<select value={target} disabled={busy} onChange={event=>setTarget(event.target.value as Target)}>
        {Object.entries(targets).map(([key,label])=><option key={key} value={key}>{label}</option>)}
      </select></label>
      {file&&/\.(?:png|jpe?g|webp|pdf)$/i.test(file.name)&&
        <p>در صورت فعال بودن استخراج بینایی، سند برای استخراج به سرویس تنظیم‌شده ارسال می‌شود.</p>}
      <ModalActions><button type="submit" form={uploadId} disabled={!file||busy}>بارگذاری و پیش‌نمایش</button></ModalActions>
    </form>
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert">{error}</p>}
    {items.length>0&&<ul className="coach-actions">{items.map(doc=><li key={doc.id}>
      <button type="button" className="secondary" disabled={busy} onClick={()=>void run(async ()=>{
        show(await request<Detail>(csrf,'/'+doc.id));
      })}><bdi>{displayName(doc)}</bdi></button>
      <span>{statuses[doc.status]}{doc.exif_stripped?' · EXIF حذف شد':''}</span>
      {removeId===doc.id?<div>
        <button type="button" disabled={busy} onClick={()=>void run(async ()=>{
          await request(csrf,'/'+doc.id,'DELETE');setItems(old=>old.filter(item=>item.id!==doc.id));
          if(detail?.document.id===doc.id){setDetail(undefined);setDraft(undefined);}
          setRemoveId('');setNotice('سند و فایل آن حذف شدند.');
        })}>حذف فایل و پیش‌نویس</button>
        <button type="button" className="secondary" onClick={()=>setRemoveId('')}>انصراف از حذف</button>
      </div>:<button type="button" className="secondary" disabled={busy} onClick={()=>setRemoveId(doc.id)}>حذف</button>}
    </li>)}</ul>}
    {detail?.draft&&draft&&<div className="coach-result">
      <h4>پیش‌نمایش <bdi>{displayName(detail.document)}</bdi></h4>
      <p>{methods[detail.document.extraction_method]} · {statuses[detail.draft.status]}</p>
      {detail.draft.warnings_json.length>0&&<ul>{detail.draft.warnings_json.map(text=><li key={text}>{text}</li>)}</ul>}
      <form className="coach-form" id={confirmId} onSubmit={event=>{event.preventDefault();if(!changed)void run(()=>finalize(true));}}>
        <section className="coach-group" inert={!editing||busy}>
          <h4 className="coach-group-title">مقادیر قابل ثبت</h4>
          <label>هدف ثبت<select value={draftTarget} onChange={event=>setDraftTarget(event.target.value as Target)}>
            {Object.entries(targets).map(([key,label])=><option value={key} key={key}>{label}</option>)}
          </select></label>
          <div className="coach-fields">{Object.entries(monetary).map(([key,label])=>{
            const value=String(draft.profile[key]??'');
            function change(next:string){
              const profile={...draft!.profile};
              if(!next.trim())delete profile[key];
              else profile[key]=key==='emergency_months_target'?Number(next):next;
              setDraft({...draft!,profile});
            }
            return key==='emergency_months_target'?<MonthsField key={key} label={label} value={value} onChange={change}/>:
              <MoneyField key={key} label={label} value={value} onChange={change}
                presets={['monthly_income','monthly_expenses','monthly_installments'].includes(key)?'monthly':undefined}/>;
          })}</div>
          <details><summary>حساب‌ها، صندوق‌ها، دارایی‌ها و بدهی‌ها</summary>
            {(Object.keys(nestedGroups) as Group[]).map(group=><RowEditor key={group} group={group}
              rows={(draft.profile[group]??[]) as RecordRow[]}
              change={rows=>setDraft({...draft,profile:{...draft.profile,[group]:rows}})}/>)}
            <label>اطلاعات بانک و هدف صندوق‌ها (JSON)<textarea dir="ltr" rows={4} value={fundsJson}
              onChange={event=>setFundsJson(event.target.value)}/></label>
          </details>
          <details><summary>تراکنش‌ها ({draft.transactions.length})</summary>
            <div className="coach-admin-table"><table>
              <thead><tr>{Object.entries(TX_FIELDS).map(([key,label])=><th key={key}>{label}</th>)}<th>عملیات</th></tr></thead>
              <tbody>{draft.transactions.map((row,index)=><tr key={index}>
                {(Object.keys(TX_FIELDS) as (keyof Transaction)[]).map(key=><td key={key}>
                  {key==='type'?<select aria-label={TX_FIELDS[key]} value={row[key]} onChange={event=>
                    setDraft({...draft,transactions:draft.transactions.map((item,i)=>i===index?
                      {...item,type:event.target.value as Transaction['type']}:item)})}>
                    <option value="income">درآمد</option><option value="expense">هزینه</option>
                  </select>:key==='amount'?<MoneyField label={TX_FIELDS[key]} value={row[key]} onChange={value=>
                    setDraft({...draft,transactions:draft.transactions.map((item,i)=>i===index?
                      {...item,amount:value}:item)})}/>:<input aria-label={TX_FIELDS[key]} value={row[key]} onChange={event=>
                    setDraft({...draft,transactions:draft.transactions.map((item,i)=>i===index?
                      {...item,[key]:event.target.value}:item)})}/>}
                </td>)}
                <td><button type="button" className="secondary" onClick={()=>setDraft({
                  ...draft,transactions:draft.transactions.filter((_,i)=>i!==index),
                })}>حذف</button></td>
              </tr>)}</tbody>
            </table></div>
            <button type="button" className="secondary" disabled={draft.transactions.length>=250} onClick={()=>setDraft({
              ...draft,transactions:[...draft.transactions,{date:'',description:'',amount:'0',type:'expense',category:''}],
            })}>افزودن تراکنش</button>
          </details>
          {draftTarget==='worksheet'&&<>
            <label>نوع کاربرگ<select value={worksheetType} onChange={event=>{
              const kind=event.target.value as keyof typeof worksheetTemplates;
              setWorksheetType(kind);setWorksheetTitle(worksheetLabels[kind]);setWorksheetJson(JSON.stringify(worksheetTemplates[kind],null,2));
            }}>{Object.entries(worksheetLabels).map(([key,label])=><option value={key} key={key}>{label}</option>)}</select></label>
            <label>عنوان<input value={worksheetTitle} required maxLength={160} onChange={event=>setWorksheetTitle(event.target.value)}/></label>
            {worksheetType==='purchase_filter'?<>
              <MoneyField presets="purchase" label="مبلغ خرید به تومان" value={String(purchaseValues.amount)} required
                onChange={amount=>changePurchase({amount})}/>
              {([['really_need','این خرید ضروری است'],['need_now','خرید را اکنون لازم دارم'],
                ['has_alternative','گزینهٔ جایگزین دارم']] as const).map(([field,label])=><label className="coach-choice" key={field}>
                <input type="checkbox" checked={Boolean(purchaseValues[field])}
                  onChange={event=>changePurchase({[field]:event.target.checked})}/>{label}
              </label>)}
              <label>یادداشت هزینه‌فرصت<textarea value={purchaseValues.opportunity_note}
                onChange={event=>changePurchase({opportunity_note:event.target.value})}/></label>
            </>:<label>مقادیر کاربرگ (JSON)<textarea dir="ltr" rows={7} value={worksheetJson}
              onChange={event=>setWorksheetJson(event.target.value)}/></label>}
          </>}
          {editing&&<ModalActions>
            {changed&&<button type="button" className="secondary" disabled={busy} onClick={()=>void run(savePreview)}>ذخیرهٔ ویرایش پیش‌نمایش</button>}
            <button type="submit" form={confirmId} disabled={busy||Boolean(changed)}>تأیید و ثبت نهایی</button>
            <button type="button" className="secondary" disabled={busy} onClick={()=>void run(()=>finalize(false))}>انصراف</button>
          </ModalActions>}
        </section>
      </form>
    </div>}
  </section>;
}
