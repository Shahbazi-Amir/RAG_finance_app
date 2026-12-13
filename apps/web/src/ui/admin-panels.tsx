'use client';

import {useEffect,useState,type FormEvent} from 'react';
import {api,HistoryFailure} from '../history/client';
import {BidiText} from './coach-panels';
import {AssessmentPackEditor} from './AssessmentPackEditor';

export type CoachAccess={admin:boolean;specialist?:boolean;organizations:{slug:string;name:string}[]};

type Role='member'|'user'|'hr_viewer'|'specialist'|'admin';
type Membership={org_slug:string;org_name:string;role:Role;is_active:boolean};
type User={user_id:string;has_profile:boolean;submitted_assessments:number;completed_actions:number;memberships:Membership[]};
type UserPage={items:User[];next_cursor:string|null};
type Knowledge={status:'unconfigured'|'ready'|'maintenance'|'disabled';label?:string};
const memarRules={
  memar_emergency_rate_pct:['سهم اضطراری (درصد)',10],
  memar_savings_rate_initial_pct:['سهم اولیهٔ پس‌انداز (درصد)',5],
  memar_savings_rate_post_emergency_pct:['پس‌انداز پس از تکمیل اضطراری (درصد)',15],
  memar_giving_rate_pct:['سهم یاری دیگران (درصد)',5],
  memar_emergency_months_min:['حداقل ماه اضطراری',3],
  memar_emergency_months_max:['حداکثر ماه اضطراری',9],
  memar_emergency_months_default:['ماه اضطراری پیش‌فرض',6],
  memar_housing_debt_cap_pct:['سقف اجاره و اقساط (درصد)',50],
  memar_opportunity_cost_annual_rate_pct:['نرخ سالانهٔ هزینه‌فرصت (درصد)',30],
} as const;
type MemarRule=keyof typeof memarRules;
const ruleKeys=Object.keys(memarRules) as MemarRule[];
const defaultRules=Object.fromEntries(ruleKeys.map(key=>[key,String(memarRules[key][1])])) as Record<MemarRule,string>;
type Settings={threshold_version?:string;knowledge_sources?:Knowledge;
  review_auto_escalate_debt_ratio_pct?:number;review_auto_escalate_narrative_assessments?:boolean;upload_max_size_mb?:number;vision_extraction_enabled?:boolean}&Partial<Record<MemarRule,number>>;
type Overview={users:number;profiles:number;submitted_assessments:number;action_completion_rate:number;knowledge_sources:Knowledge};
type StatusKey='green'|'yellow'|'red';
type Priority='debt'|'savings'|'emergency';
type ReleasedReport={suppressed:false;participation_rate:number;average_score:number;
  distribution:Record<StatusKey,number>;priorities:Priority[]};
type Report=ReleasedReport|{suppressed:true;min_required:number};

const roles:Record<Role,string>={member:'عضو',user:'کاربر',hr_viewer:'ناظر HR',specialist:'متخصص',admin:'مدیر'};
const sourceStatuses:Record<Knowledge['status'],string>={
  unconfigured:'تنظیم‌نشده',ready:'آماده',maintenance:'در حال نگه‌داری',disabled:'غیرفعال',
};
const statusLabels:Record<StatusKey,string>={green:'سبز',yellow:'زرد',red:'قرمز'};
const priorityLabels:Record<Priority,string>={debt:'مدیریت بدهی و اقساط',savings:'افزایش پس‌انداز',emergency:'تقویت صندوق اضطراری'};
const statusKeys=['green','yellow','red'] as const;
const format=new Intl.NumberFormat('fa-IR',{maximumFractionDigits:1});

async function request<T>(path:string,method:'GET'|'PUT'|'PATCH'='GET',
                          body?:unknown,csrf?:string,signal?:AbortSignal):Promise<T>{
  return await api(path,method,body,signal,csrf) as T;
}

function errorMessage(error:unknown){
  if(error instanceof HistoryFailure&&(error.status===401||error.status===403))
    return 'دسترسی به این بخش مجاز نیست یا نشست پایان یافته است.';
  if(error instanceof HistoryFailure&&error.status===422)return 'مقادیر فرم را بررسی کنید.';
  return 'دریافت یا ذخیرهٔ اطلاعات انجام نشد. دوباره تلاش کنید.';
}

function Metric({label,value,percent=false}:{label:string;value:number|string;percent?:boolean}){
  return <div><dt>{label}</dt><dd>{typeof value==='number'?
    <bdi dir="ltr">{format.format(value)}{percent?'٪':''}</bdi>:<BidiText text={value}/>}</dd></div>;
}

export function AdminPanel({csrf}:{csrf:string}){
  const [overview,setOverview]=useState<Overview|null>(null);
  const [users,setUsers]=useState<User[]>([]);
  const [cursor,setCursor]=useState<string|null>(null);
  const [version,setVersion]=useState('');
  const [debtThreshold,setDebtThreshold]=useState('50');
  const [narrative,setNarrative]=useState(true);
  const [uploadLimit,setUploadLimit]=useState('10');
  const [vision,setVision]=useState(false);
  const [financialRules,setFinancialRules]=useState(defaultRules);
  const [sourceStatus,setSourceStatus]=useState<Knowledge['status']>('unconfigured');
  const [sourceLabel,setSourceLabel]=useState('');
  const [loaded,setLoaded]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    const signal=controller.signal;
    void Promise.all([
      request<Overview>('admin/overview','GET',undefined,undefined,signal),
      request<UserPage>('admin/users','GET',undefined,undefined,signal),
      request<Settings>('admin/settings','GET',undefined,undefined,signal),
    ]).then(([metrics,page,settings])=>{
      if(signal.aborted)return;
      setOverview(metrics);setUsers(page.items);setCursor(page.next_cursor);
      setVersion(settings.threshold_version??'');
      setDebtThreshold(String(settings.review_auto_escalate_debt_ratio_pct??50));
      setNarrative(settings.review_auto_escalate_narrative_assessments??true);
      setUploadLimit(String(settings.upload_max_size_mb??10));
      setVision(settings.vision_extraction_enabled??false);
      setFinancialRules(Object.fromEntries(ruleKeys.map(key=>[key,String(settings[key]??memarRules[key][1])])) as Record<MemarRule,string>);
      setSourceStatus(settings.knowledge_sources?.status??'unconfigured');
      setSourceLabel(settings.knowledge_sources?.label??'');
    }).catch(error=>{if(!signal.aborted)setError(errorMessage(error));})
      .finally(()=>{if(!signal.aborted)setLoaded(true);});
    return ()=>controller.abort();
  },[]);

  async function nextPage(){
    if(!cursor||busy)return;
    setBusy(true);setError('');setNotice('');
    try{
      const data=await request<UserPage>('admin/users?cursor='+encodeURIComponent(cursor));
      setUsers(old=>[...old,...data.items]);setCursor(data.next_cursor);
    }catch(error){setError(errorMessage(error));}
    finally{setBusy(false);}
  }

  async function changeMember(user:User,member:Membership,change:Partial<Pick<Membership,'role'|'is_active'>>){
    if(busy)return;
    setBusy(true);setError('');setNotice('');
    try{
      const response=await request<Pick<Membership,'role'|'is_active'|'org_slug'>>(
        'admin/users/'+encodeURIComponent(user.user_id),'PATCH',{org_slug:member.org_slug,...change},csrf);
      setUsers(old=>old.map(item=>item.user_id!==user.user_id?item:{...item,
        memberships:item.memberships.map(value=>value.org_slug===response.org_slug?{...value,...response}:value)}));
      setNotice('عضویت به‌روز شد.');
    }catch(error){setError(errorMessage(error));}
    finally{setBusy(false);}
  }

  async function saveSettings(event:FormEvent){
    event.preventDefault();
    if(busy)return;
    setBusy(true);setError('');setNotice('');
    try{
      const result=await request<Settings>('admin/settings','PUT',{
        ...(version.trim()?{threshold_version:version.trim()}:{}),
        review_auto_escalate_debt_ratio_pct:Number(debtThreshold),
        review_auto_escalate_narrative_assessments:narrative,
        upload_max_size_mb:Number(uploadLimit),vision_extraction_enabled:vision,
        ...Object.fromEntries(ruleKeys.map(key=>[key,Number(financialRules[key])])),
        ...(sourceLabel.trim()?{knowledge_sources:{label:sourceLabel.trim(),status:sourceStatus}}:{}),
      },csrf);
      const knowledge=result.knowledge_sources;
      if(knowledge)setOverview(old=>old?{...old,knowledge_sources:knowledge}:old);
      setNotice('تنظیمات ذخیره شد.');
    }catch(error){setError(errorMessage(error));}
    finally{setBusy(false);}
  }

  return <div dir="rtl">
    <h2>پنل مدیریت</h2>
    {!loaded&&<p role="status">در حال بارگیری پنل مدیریت…</p>}
    {error&&<p role="alert">{error}</p>}
    {notice&&<p role="status">{notice}</p>}
    {overview&&<>
      <AssessmentPackEditor csrf={csrf}/>
      <dl className="coach-metrics">
        <Metric label="کاربران ثبت‌شده" value={overview.users}/>
        <Metric label="کاربران دارای پروفایل" value={overview.profiles}/>
        <Metric label="آزمون‌های تکمیل‌شده" value={overview.submitted_assessments}/>
        <Metric label="نرخ تکمیل اقدام‌ها" value={overview.action_completion_rate} percent/>
        <Metric label="وضعیت منابع دانشی" value={sourceStatuses[overview.knowledge_sources.status]??'نامشخص'}/>
      </dl>
      <h3>کاربران و عضویت‌ها</h3>
      <div className="coach-admin-table"><table>
        <thead><tr><th scope="col">شناسهٔ کاربر</th><th scope="col">پروفایل</th><th scope="col">آزمون تکمیل‌شده</th>
          <th scope="col">اقدام انجام‌شده</th><th scope="col">نقش و وضعیت عضویت</th></tr></thead>
        <tbody>{users.map(user=><tr key={user.user_id}>
          <th scope="row"><bdi>{user.user_id}</bdi></th><td>{user.has_profile?'ثبت شده':'—'}</td>
          <td><bdi>{format.format(user.submitted_assessments)}</bdi></td>
          <td><bdi>{format.format(user.completed_actions)}</bdi></td>
          <td>{user.memberships.length?user.memberships.map(member=><div key={member.org_slug} className="coach-admin-member">
            <strong><BidiText text={member.org_name}/></strong>
            <label>نقش<select value={member.role} disabled={busy}
              onChange={event=>void changeMember(user,member,{role:event.target.value as Role})}>
              {(Object.keys(roles) as Role[]).map(role=><option key={role} value={role}>{roles[role]}</option>)}
            </select></label>
            <label className="coach-choice"><input type="checkbox" checked={member.is_active} disabled={busy}
              onChange={()=>void changeMember(user,member,{is_active:!member.is_active})}/>فعال</label>
          </div>):'بدون عضویت سازمانی'}</td>
        </tr>)}</tbody>
      </table></div>
      {cursor&&<button type="button" className="secondary" disabled={busy} onClick={()=>void nextPage()}>کاربران بیشتر</button>}
      <form className="coach-form" onSubmit={saveSettings}>
        <fieldset disabled={busy}>
          <legend>تنظیمات سامانه</legend>
          <div className="coach-fields">
            <label>نسخهٔ آستانه‌ها<input dir="ltr" value={version} maxLength={64}
              pattern={String.raw`[A-Za-z0-9._\-]{1,64}`} onChange={event=>setVersion(event.target.value)}/></label>
            <label>نام منابع دانشی<input value={sourceLabel} required={sourceStatus!=='unconfigured'} maxLength={120}
              onChange={event=>setSourceLabel(event.target.value)}/></label>
            <label>وضعیت منابع<select value={sourceStatus} onChange={event=>setSourceStatus(event.target.value as Knowledge['status'])}>
              {(Object.keys(sourceStatuses) as Knowledge['status'][]).map(status=>
                <option key={status} value={status}>{sourceStatuses[status]}</option>)}
            </select></label>
          </div>
          <div className="coach-fields">
            <label>آستانهٔ ارجاع نسبت اقساط به درآمد (درصد)<input type="number" min={0} max={100}
              required value={debtThreshold} onChange={event=>setDebtThreshold(event.target.value)}/></label>
            <label className="coach-choice"><input type="checkbox" checked={narrative}
              onChange={event=>setNarrative(event.target.checked)}/>ارجاع خودکار پاسخ‌های تشریحی</label>
          </div>
          <fieldset>
            <legend>قواعد مدل سه‌صندوقی</legend>
            <div className="coach-fields">{ruleKeys.map(key=>{
              const months=key.includes('_months_');
              return <label key={key}>{memarRules[key][0]}
                <input type="number" min={months?3:0} max={months?9:100} step={1} required value={financialRules[key]}
                  onChange={event=>setFinancialRules({...financialRules,[key]:event.target.value})}/>
              </label>;
            })}</div>
          </fieldset>
          <fieldset>
            <legend>بارگذاری اسناد</legend>
            <div className="coach-fields">
              <label>سقف فایل (مگابایت)<input type="number" min={1} max={10} step={1} required value={uploadLimit}
                onChange={event=>setUploadLimit(event.target.value)}/></label>
              <label className="coach-choice"><input type="checkbox" checked={vision}
                onChange={event=>setVision(event.target.checked)}/>استخراج بینایی برای عکس و PDF</label>
            </div>
          </fieldset>
          <button type="submit">ذخیرهٔ تنظیمات</button>
        </fieldset>
      </form>
    </>}
  </div>;
}

function downloadReport(report:ReleasedReport,formatType:'json'|'csv'){
  const {participation_rate,average_score,distribution,priorities}=report;
  const content=formatType==='json'?
    JSON.stringify({participation_rate,average_score,distribution,priorities},null,2):
    '\uFEFFشاخص,مقدار\n'+[
      ['نرخ مشارکت',participation_rate],['میانگین امتیاز',average_score],
      ...statusKeys.map(key=>[statusLabels[key],distribution[key]]),
      ...priorities.map(key=>['اولویت بهبود',priorityLabels[key]]),
    ].map(row=>row.join(',')).join('\n');
  const mime=formatType==='json'?'application/json':'text/csv;charset=utf-8';
  const url=URL.createObjectURL(new Blob([content],{type:mime}));
  const link=document.createElement('a');
  link.href=url;link.download='hr-report.'+formatType;link.click();
  window.setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export function HrPanel({organizations}:{organizations:CoachAccess['organizations']}){
  const [selected,setSelected]=useState('');
  const [response,setResponse]=useState<{org:string;report:Report}|null>(null);
  const [failure,setFailure]=useState<{org:string;message:string}|null>(null);
  const org=organizations.find(item=>item.slug===selected)?.slug??organizations[0]?.slug;
  useEffect(()=>{
    if(!org)return;
    const controller=new AbortController();
    const signal=controller.signal;
    void request<Report>('hr/report?org='+encodeURIComponent(org),'GET',undefined,undefined,signal)
      .then(report=>{if(!signal.aborted){setFailure(null);setResponse({org,report});}})
      .catch(error=>{if(!signal.aborted){setResponse(null);setFailure({org,message:errorMessage(error)});}});
    return ()=>controller.abort();
  },[org]);
  const report=response?.org===org?response?.report:null;
  const error=failure?.org===org?failure?.message:null;

  return <div dir="rtl">
    <h2>گزارش سازمانی <bdi>HR</bdi></h2>
    {organizations.length>1&&<label className="coach-organization-picker">سازمان
      <select value={org} onChange={event=>setSelected(event.target.value)}>
        {organizations.map(item=><option value={item.slug} key={item.slug}>{item.name}</option>)}
      </select>
    </label>}
    {error?<p role="alert">{error}</p>:!report?<p role="status">در حال بارگیری گزارش…</p>:
      report.suppressed?<p className="coach-result" role="status">
        برای حفظ حریم خصوصی، گزارش پس از رسیدن به حد نصاب <bdi>{format.format(report.min_required)}</bdi> نفر نمایش داده می‌شود.
      </p>:<>
        <dl className="coach-metrics">
          <Metric label="نرخ مشارکت" value={report.participation_rate} percent/>
          <Metric label="میانگین امتیاز سلامت مالی" value={report.average_score}/>
        </dl>
        <h3>توزیع وضعیت سلامت مالی</h3>
        <ul className="coach-hr-distribution">{statusKeys.map(key=><li key={key} data-color={key}>
          <span>{statusLabels[key]}</span><bdi dir="ltr">{format.format(report.distribution[key])}٪</bdi>
          <progress aria-label={statusLabels[key]} value={report.distribution[key]} max={100}/>
        </li>)}</ul>
        <h3>اولویت‌های بهبود</h3>
        {report.priorities.length?<ul>{report.priorities.map(key=><li key={key}>{priorityLabels[key]}</li>)}</ul>:
          <p>اولویت مشترکی به حد نصاب انتشار نرسید.</p>}
        <div className="coach-form-footer">
          <button type="button" onClick={()=>downloadReport(report,'json')}>خروجی <bdi>JSON</bdi></button>
          <button type="button" onClick={()=>downloadReport(report,'csv')}>خروجی <bdi>CSV</bdi></button>
        </div>
      </>}
  </div>;
}
