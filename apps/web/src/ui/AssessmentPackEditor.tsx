'use client';

import {FormError,persianError} from './persian-errors';

import {financialDisplayLabel} from './coach-panels';

import {useEffect,useState} from 'react';

const endpoint='/api/history/admin/assessment-packs';
const renderers={
  standard_likert:'لیکرت',radar_24:'چرخ زندگی مالی',radar_6:'رضایت شغلی',
  ladder_5:'پلکان توانمندی',allocation_band:'بازه‌های ترکیب سرمایه‌گذاری',
} as const;
type Renderer=keyof typeof renderers;
type Band={min:number;max:number;equity:number;fixed_income:number};
type Question={id:string;text:string;group?:string;choices?:Record<string,string>;points?:Record<string,number>};
type Definition={pack_code:string;title:string;description:string;renderer_type:Renderer;
  questions_json:Question[];scoring_config_json:{bands?:Band[];question_count?:number};
  is_primary:boolean;sort_order:number;source_reference:Record<string,unknown>};
type Version=Definition&{id:number;version_code:string;status:'draft'|'published'|'archived'};
const labels={draft:'پیش‌نویس',published:'منتشرشده',archived:'آرشیوشده'};
const likert={'1':'کاملاً مخالف','2':'مخالف','3':'نه موافق و نه مخالف','4':'موافق','5':'کاملاً موافق'};
const ladder={'1':'ناتوانی مالی','2':'تقلای مالی','3':'تعادل مالی','4':'تاب‌آوری مالی','5':'رفاه مالی'};
const empty:Definition={pack_code:'',title:'',description:'',renderer_type:'standard_likert',
  questions_json:[],scoring_config_json:{},is_primary:false,sort_order:100,source_reference:{}};

async function request<T>(csrf:string,path='',method='GET',body?:unknown):Promise<T>{
  const response=await fetch(endpoint+path,{method,cache:'no-store',credentials:'same-origin',
    headers:method==='GET'?undefined:{'Content-Type':'application/json','X-CSRF-Token':csrf},
    body:method==='GET'?undefined:JSON.stringify(body??{})});
  const data=await response.json().catch(()=>null);
  if(!response.ok){
    throw new FormError(response.status);
  }
  return data as T;
}

function definition(version:Definition):Definition{
  const {pack_code,title,description,renderer_type,questions_json,scoring_config_json,
    is_primary,sort_order,source_reference}=version;
  return {pack_code,title,description,renderer_type,questions_json,scoring_config_json,
    is_primary,sort_order,source_reference};
}

export function AssessmentPackEditor({csrf}:{csrf:string}){
  const [versions,setVersions]=useState<Version[]>([]);
  const [selected,setSelected]=useState<Version|null>(null);
  const [form,setForm]=useState<Definition|null>(null);
  const [importText,setImportText]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [dirty,setDirty]=useState(false);

  useEffect(()=>{
    let mounted=true;
    void request<{items:Version[]}>(csrf).then(({items})=>{if(mounted)setVersions(items);})
      .catch(cause=>{if(mounted)setError(persianError(cause));});
    return ()=>{mounted=false;};
  },[csrf]);

  function select(version:Version|null){
    setSelected(version);setForm(version?definition(version):empty);
    setError('');setNotice('');setDirty(!version);
  }

  function change(patch:Partial<Definition>){
    setForm(current=>current?{...current,...patch}:current);
    setDirty(true);setNotice('');
  }

  async function run(action:()=>Promise<void>){
    if(busy)return;
    setBusy(true);setError('');setNotice('');
    try{await action();}
    catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }

  async function updateVersion(path:string,method:string,body?:unknown){
    const version=await request<Version>(csrf,path,method,body);
    select(version);
    setNotice('نسخهٔ بسته ذخیره شد.');
    const {items}=await request<{items:Version[]}>(csrf);
    setVersions(items);
  }

  function updateQuestion(index:number,patch:Partial<Question>){
    if(form)change({questions_json:form.questions_json.map((q,i)=>i===index?{...q,...patch}:q)});
  }

  function addQuestion(){
    if(!form)return;
    let number=1;
    while(form.questions_json.some(question=>question.id===String(number)))number++;
    const question:Question={id:String(number),text:''};
    if(form.renderer_type==='radar_24')question.group='';
    if(form.renderer_type==='ladder_5')question.choices=ladder;
    if(['standard_likert','radar_24'].includes(form.renderer_type))question.choices=likert;
    if(form.renderer_type==='allocation_band')question.choices={};
    const questions=[...form.questions_json,question];
    if(form.renderer_type==='allocation_band'&&questions.every(q=>/^\d+$/.test(q.id))){
      questions.sort((a,b)=>Number(a.id)-Number(b.id));
    }
    change({questions_json:questions});
  }

  async function exportVersion(version:Version){
    const result=await request<Definition>(csrf,'/'+version.id+'/export');
    const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
    const link=document.createElement('a');
    link.href=url;link.download=version.version_code+'.json';link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }

  const editable=selected===null||selected.status==='draft';
  const bands=form?.scoring_config_json.bands??[];
  function setBands(next:Band[]){
    if(form)change({scoring_config_json:{...form.scoring_config_json,bands:next}});
  }

  return <section dir="rtl">
    <h3>مدیریت بسته‌های آزمون</h3>
    <div className="coach-form-footer">
      <button type="button" className="secondary" disabled={busy} onClick={()=>select(null)}>پیش‌نویس جدید</button>
      <label>نسخهٔ بسته
        <select value={selected?.id??''} disabled={busy} onChange={event=>{
          const version=versions.find(item=>item.id===Number(event.target.value));
          if(version)select(version);
        }}>
          <option value="" disabled>انتخاب نسخه</option>
          {versions.map(version=><option key={version.id} value={version.id}>
            {financialDisplayLabel(version.title)} · {labels[version.status]} · {version.version_code}
          </option>)}
        </select>
      </label>
    </div>
    {selected&&<div className="coach-form-footer">
      <button type="button" disabled={busy} onClick={()=>void run(
        ()=>updateVersion('','POST',{from_version_id:selected.id})
      )}>ساخت نسخهٔ پیش‌نویس از این نسخه</button>
      <button type="button" disabled={busy||dirty} onClick={()=>void run(async ()=>{
        const result=await request<{valid:boolean;errors:string[]}>(csrf,'/'+selected.id+'/validate','POST');
        if(result.valid)setNotice('بسته برای انتشار معتبر است.');
        else setError(result.errors.join('، '));
      })}>اعتبارسنجی</button>
      {selected.status==='draft'&&<button type="button" disabled={busy||dirty}
        onClick={()=>void run(()=>updateVersion('/'+selected.id+'/publish','POST'))}>انتشار</button>}
      {selected.status!=='archived'&&<button type="button" className="secondary" disabled={busy||dirty}
        onClick={()=>void run(()=>updateVersion('/'+selected.id+'/archive','POST'))}>آرشیو</button>}
      <button type="button" className="secondary" disabled={busy}
        onClick={()=>void run(()=>exportVersion(selected))}>دریافت JSON</button>
    </div>}
    {form&&<form className="coach-form" onSubmit={event=>{
      event.preventDefault();
      const payload=form.renderer_type==='allocation_band'&&form.scoring_config_json.question_count===undefined?
        {...form,scoring_config_json:{...form.scoring_config_json,question_count:form.questions_json.length}}:form;
      void run(()=>updateVersion(selected?'/'+selected.id:'',selected?'PUT':'POST',payload));
    }}>
      <section className="coach-group" inert={busy||!editable}>
        <h4 className="coach-group-title">تعریف نسخه</h4>
        <div className="coach-fields">
          <label>شناسهٔ بسته<input dir="ltr" required value={form.pack_code} maxLength={48} readOnly={Boolean(selected)}
            onChange={event=>change({pack_code:event.target.value})}/></label>
          <label>عنوان<input required maxLength={200} value={financialDisplayLabel(form.title)}
            onChange={event=>change({title:event.target.value})}/></label>
          <label>نوع نمایش<select value={form.renderer_type}
            onChange={event=>change({renderer_type:event.target.value as Renderer})}>
            {(Object.keys(renderers) as Renderer[]).map(renderer=><option key={renderer} value={renderer}>{renderers[renderer]}</option>)}
          </select></label>
          <label>توضیحات<textarea maxLength={2000} value={financialDisplayLabel(form.description)}
            onChange={event=>change({description:event.target.value})}/></label>
          <label>مرجع اثر<input value={financialDisplayLabel(String(form.source_reference.title??''))}
            onChange={event=>change({source_reference:{...form.source_reference,title:event.target.value}})}/></label>
          <label>ترتیب نمایش<input type="number" value={form.sort_order}
            onChange={event=>change({sort_order:Number(event.target.value)})}/></label>
          <label><input type="checkbox" checked={form.is_primary}
            onChange={event=>change({is_primary:event.target.checked})}/> بستهٔ اصلی</label>
        </div>
        {form.questions_json.map((question,index)=><section className="coach-group" key={index}>
          <h4 className="coach-group-title">سؤال {index+1}</h4>
          <label>شناسهٔ سؤال<input dir="ltr" required value={question.id}
            onChange={event=>updateQuestion(index,{id:event.target.value})}/></label>
          <label>متن سؤال<textarea required maxLength={800} value={question.text}
            onChange={event=>updateQuestion(index,{text:event.target.value})}/></label>
          {form.renderer_type==='radar_24'&&<label>سرفصل<input required value={question.group??''}
            onChange={event=>updateQuestion(index,{group:event.target.value})}/></label>}
          {Object.entries(question.choices??{}).map(([key,label])=><div key={key} className="coach-fields">
            <label>گزینه {key}<input required maxLength={300} value={label}
              onChange={event=>updateQuestion(index,{choices:{...question.choices,[key]:event.target.value}})}/></label>
            {form.renderer_type==='allocation_band'&&<>
              <label>امتیاز<input type="number" min={0} max={100} value={question.points?.[key]??0}
                onChange={event=>updateQuestion(index,{points:{...question.points,[key]:Number(event.target.value)}})}/></label>
              <button type="button" className="secondary" onClick={()=>{
                const choices={...question.choices},points={...question.points};
                delete choices[key];delete points[key];updateQuestion(index,{choices,points});
              }}>حذف گزینه</button>
            </>}
          </div>)}
          {form.renderer_type==='allocation_band'&&<button type="button" className="secondary" onClick={()=>{
            const choices={...question.choices},points={...question.points};
            let key=Object.keys(choices).length+1;
            while(String(key) in choices)key++;
            updateQuestion(index,{choices:{...choices,[key]:''},points:{...points,[key]:0}});
          }}>افزودن گزینه</button>}
          <button type="button" className="secondary"
            onClick={()=>change({questions_json:form.questions_json.filter((_,i)=>i!==index)})}>حذف سؤال</button>
        </section>)}
        <button type="button" className="secondary" onClick={addQuestion}>افزودن سؤال</button>
        {form.renderer_type==='allocation_band'&&<section className="coach-group">
          <h4 className="coach-group-title">بازه‌های امتیاز</h4>
          <label>تعداد سؤالات برای انتشار<input type="number" min={1} max={100}
            value={form.scoring_config_json.question_count??form.questions_json.length}
            onChange={event=>change({scoring_config_json:{...form.scoring_config_json,question_count:Number(event.target.value)}})}/></label>
          {bands.map((band,index)=><div key={index} className="coach-fields">
            {(['min','max','equity'] as const).map((field,i)=><label key={field}>
              {['از امتیاز','تا امتیاز','درصد سهامی'][i]}
              <input type="number" min={0} max={field==='equity'?100:10000} value={band[field]} onChange={event=>{
                const value=Number(event.target.value);
                setBands(bands.map((item,j)=>j===index?
                  {...item,[field]:value,...(field==='equity'?{fixed_income:100-value}:{})}:item));
              }}/>
            </label>)}
            <span>درآمد ثابت · <bdi dir="ltr">{band.fixed_income.toLocaleString('fa-IR')}٪</bdi></span>
            <button type="button" className="secondary" onClick={()=>setBands(bands.filter((_,i)=>i!==index))}>حذف بازه</button>
          </div>)}
          <button type="button" className="secondary" onClick={()=>{
            const min=(bands.at(-1)?.max??-1)+1;
            setBands([...bands,{min,max:min,equity:0,fixed_income:100}]);
          }}>افزودن بازه</button>
        </section>}
        {editable&&<button type="submit" disabled={!dirty}>ذخیرهٔ پیش‌نویس</button>}
      </section>
    </form>}
    <details>
      <summary>ورود بسته از JSON</summary>
      <label>فایل تعریف بسته<input type="file" accept=".json,application/json" disabled={busy}
        onChange={event=>{const file=event.target.files?.[0];if(file)void run(async ()=>{
          if(file.size>60_000)throw new Error('اندازهٔ فایل بیش از حد مجاز است.');
          setImportText(await file.text());
        });}}/></label>
      <label>تعریف بسته<textarea dir="ltr" value={importText} maxLength={60_000}
        onChange={event=>setImportText(event.target.value)}/></label>
      <button type="button" disabled={busy||!importText.trim()} onClick={()=>void run(async ()=>{
        let payload;
        try{payload=JSON.parse(importText);}catch{throw new Error('ساختار JSON معتبر نیست.');}
        await updateVersion('/import','POST',payload);
        setImportText('');
      })}>ورود پیش‌نویس</button>
    </details>
    {error&&<p role="alert">{error}</p>}
    {notice&&<p role="status">{notice}</p>}
  </section>;
}
