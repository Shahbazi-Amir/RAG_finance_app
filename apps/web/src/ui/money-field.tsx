'use client';

import {useId,useRef,useState} from 'react';
import {BidiText} from './answer-markdown';

type Unit='toman'|'rial';
const number=new Intl.NumberFormat('fa-IR');
const digits=(value:string)=>value.replace(/[۰-۹٠-٩]/gu,c=>String(c.charCodeAt(0)%16));

export function groupMoney(value:string){
  const normalized=digits(value).replaceAll('٬',',').replaceAll('٫','.');
  if(!/^\+?[0-9,]+(?:\.[0-9]*)?$/.test(normalized))return value;
  const [whole,fraction]=normalized.replaceAll(',','').split('.');
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(fraction===undefined?'':'.'+fraction);
}

export function amountInToman(value:string,unit:Unit):bigint|null{
  const cleaned=value.trim().replace(/[۰-۹٠-٩]/gu,c=>String(c.charCodeAt(0)%16))
    .replaceAll('٬',',').replaceAll('٫','.').replaceAll('ي','ی').replace(/\s+/gu,' ').toLowerCase();
  if(cleaned.length>128)return null;
  const match=/^\+?((?:[0-9]{1,3}([ ,_])[0-9]{3}(?:\2[0-9]{3})*|[0-9]+)(?:\.[0-9]+)?)\s*(هزار|میلیون|میلیارد)?\s*(ریال|تومان|rial|toman)?$/u.exec(cleaned);
  if(!match)return null;
  const [whole,fraction='']=match[1].replace(/[ ,_]/gu,'').split('.');
  const scale=match[3]==='میلیارد'?1_000_000_000n:match[3]==='میلیون'?1_000_000n:match[3]==='هزار'?1000n:1n;
  const rial=match[4]?['ریال','rial'].includes(match[4]):unit==='rial';
  const base=10n**BigInt(fraction.length)*(rial?10n:1n);
  const amount=(BigInt(whole+fraction)*scale+base/2n)/base;
  return amount<=9223372036854775807n?amount:null;
}

export function tomanLabel(value:bigint){
  const negative=value<0n;
  if(negative)value=-value;
  const words=[];
  for(const [scale,label] of [[1_000_000_000n,'میلیارد'],[1_000_000n,'میلیون'],[1000n,'هزار']] as const){
    const part=value/scale;
    if(part)words.push(`${number.format(part)} ${label}`);
    value%=scale;
  }
  if(value||!words.length)words.push(number.format(value));
  return (negative?'−':'')+words.join(' و ')+' تومان';
}

const units=['','یک','دو','سه','چهار','پنج','شش','هفت','هشت','نه','ده','یازده','دوازده','سیزده','چهارده','پانزده','شانزده','هفده','هجده','نوزده'];
const tens=['','','بیست','سی','چهل','پنجاه','شصت','هفتاد','هشتاد','نود'];
const hundreds=['','صد','دویست','سیصد','چهارصد','پانصد','ششصد','هفتصد','هشتصد','نهصد'];
const scales=['','هزار','میلیون','میلیارد','تریلیون','کوادریلیون','کوینتیلیون'];

export function tomanWords(amount:bigint){
  const negative=amount<0n;
  let remainder=negative?-amount:amount;
  const groups:string[]=[];
  for(const scale of scales){
    if(remainder===0n)break;
    const value=Number(remainder%1000n);
    remainder/=1000n;
    if(!value)continue;
    const tail=value%100;
    const words=[hundreds[Math.floor(value/100)],...(tail<20?[units[tail]]:[tens[Math.floor(tail/10)],units[tail%10]])];
    groups.unshift(words.filter(Boolean).join(' و ')+(scale?' '+scale:''));
  }
  return (negative?'منفی ':'')+(groups.join(' و ')||'صفر')+' تومان';
}

export function CurrencyInput({label,value,onChange,required=false,unit='toman',presets,spellOut=false}:{
  label:string;value:string;onChange:(value:string)=>void;required?:boolean;unit?:Unit;presets?:'purchase'|'monthly';spellOut?:boolean;
}){
  const id=useId();
  const inputRef=useRef<HTMLInputElement>(null);
  const [rejected,setRejected]=useState(false);
  const amount=amountInToman(value,unit);
  const invalid=Boolean(value.trim()&&amount===null);
  const choices=presets==='purchase'?[[500_000n,false],[1_000_000n,false],[5_000_000n,false],[10_000_000n,false]] as const:
    presets==='monthly'?[[5_000_000n,true],[10_000_000n,true],[50_000_000n,false]] as const:[];
  return <div className="money-field">
    <label htmlFor={id}>{label}</label>
    <input id={id} ref={inputRef} dir="ltr" inputMode="decimal" maxLength={128} required={required}
      aria-invalid={invalid||undefined} aria-describedby={amount===null&&!rejected&&!invalid?undefined:id+'-hint'} value={groupMoney(value)}
      onChange={event=>{
        const input=event.currentTarget;
        const typed=digits(input.value).replaceAll('٬',',').replaceAll('٫','.');
        if(!/^[0-9,]*(?:\.[0-9]*)?$/.test(typed)){
          setRejected(true);
          return;
        }
        setRejected(false);
        const formatted=groupMoney(typed);
        const right=input.value.slice(input.selectionStart??input.value.length).replaceAll(',','').length;
        onChange(formatted.replace(/^([+]?[0-9,]+(?:\.[0-9]*)?)$/,digits=>digits.replaceAll(',','')));
        if(formatted!==input.value)requestAnimationFrame(()=>{
          if(document.activeElement!==input||input.value!==formatted)return;
          let cursor=formatted.length,remaining=right;
          while(cursor>0&&remaining>0){
            cursor--;
            if(formatted[cursor]!==',')remaining--;
          }
          input.setSelectionRange(cursor,cursor);
        });
      }}/>
    {rejected||invalid?<small id={id+'-hint'} role="status">مبلغ را با رقم وارد کنید.</small>:
      amount!==null&&<small id={id+'-hint'}><BidiText text={spellOut?tomanWords(amount):tomanLabel(amount)}/></small>}
    {choices.length>0&&<div className="quick-values" role="group" aria-label={'انتخاب سریع '+label}>
      {choices.map(([choice,add])=><button type="button" className="coach-chip" key={String(choice)}
        onClick={()=>{
          const selected=(add?(amount??0n):0n)+choice;
          if(selected>9223372036854775807n)return;
          setRejected(false);
          inputRef.current?.setCustomValidity('');
          onChange(String(selected*(unit==='rial'?10n:1n)));
        }}><bdi dir="ltr">{(add?'+':'')+tomanLabel(choice).replace(/ تومان$/u,'')}</bdi></button>)}
    </div>}
  </div>;
}

export {CurrencyInput as MoneyField};

export function MonthsField({label,value,onChange,min,max,required=false}:{
  label:string;value:string;onChange:(value:string)=>void;min?:number;max?:number;required?:boolean;
}){
  const id=useId();
  const inputRef=useRef<HTMLInputElement>(null);
  return <div className="money-field">
    <label htmlFor={id}>{label}</label>
    <input id={id} ref={inputRef} type="number" min={min} max={max} required={required} value={value}
      onChange={event=>onChange(event.target.value)}/>
    <div className="quick-values month-options" role="group" aria-label={'انتخاب سریع '+label}>
      {[3,6,9,12].map(month=><button key={month} className="coach-chip" type="button"
        aria-pressed={Number(value)===month} disabled={month<(min??0)||month>(max??Infinity)}
        title={month>(max??Infinity)?'حداکثر هدف قابل ثبت '+number.format(max!)+' ماه است.':undefined}
        onClick={()=>{inputRef.current?.setCustomValidity('');onChange(String(month));}}>{number.format(month)} ماه</button>)}
    </div>
  </div>;
}
