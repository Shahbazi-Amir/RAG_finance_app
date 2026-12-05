export function responseFeatureEnabled(value:string|undefined):boolean{
  return value?.trim().toLowerCase()!=='false'&&value?.trim()!=='0';
}

export function responseSeconds(milliseconds:number):string{
  return new Intl.NumberFormat('fa-IR',{maximumFractionDigits:1}).format(Math.max(0,milliseconds)/1000)+' ثانیه';
}

export const showResponseTimer=responseFeatureEnabled(process.env.NEXT_PUBLIC_SHOW_RESPONSE_TIMER);
export const showCitations=responseFeatureEnabled(process.env.NEXT_PUBLIC_SHOW_CITATIONS);
