'use client';

import {useId} from 'react';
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

export function MoneyField({label,value,onChange,required=false,unit='toman',slider=false}:{
  label:string;value:string;onChange:(value:string)=>void;required?:boolean;unit?:Unit;slider?:boolean;
}){
  const id=useId();
  const amount=amountInToman(value,unit);
  const position=Number(amount!==null&&amount<=BigInt(Number.MAX_SAFE_INTEGER)?amount:0n);
  const max=Math.min(Number.MAX_SAFE_INTEGER,Math.max(100_000_000,10**Math.ceil(Math.log10(Math.max(1,position)))));
  return <div className="money-field">
    <label htmlFor={id}>{label}</label>
    <input id={id} dir="ltr" inputMode="decimal" maxLength={128} required={required}
      aria-describedby={amount===null?undefined:id+'-hint'} value={groupMoney(value)}
      onChange={event=>{
        const input=event.currentTarget;
        const formatted=groupMoney(input.value);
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
    {amount!==null&&<small id={id+'-hint'}><BidiText text={tomanLabel(amount)}/></small>}
    {slider&&<input type="range" min={0} max={max} step={1} value={position}
      aria-label={label+'، تنظیم کشیدنی'} aria-valuetext={tomanLabel(BigInt(position))}
      onChange={event=>onChange(String(BigInt(event.target.value)*(unit==='rial'?10n:1n)))}/>}
  </div>;
}

export function MonthsField({label,value,onChange,min,max,required=false}:{
  label:string;value:string;onChange:(value:string)=>void;min?:number;max?:number;required?:boolean;
}){
  const id=useId();
  const current=value===''?undefined:Number(value);
  const low=min??Math.min(3,current??3),high=max??Math.max(9,current??9);
  return <div className="money-field">
    <label htmlFor={id}>{label}</label>
    <input id={id} type="number" min={min} max={max} required={required} value={value}
      onChange={event=>onChange(event.target.value)}/>
    <input type="range" aria-label={label+'، تنظیم کشیدنی'} min={low} max={high}
      value={Math.max(low,Math.min(high,current??low))} onChange={event=>onChange(event.target.value)}/>
  </div>;
}
