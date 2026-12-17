export function responseFeatureEnabled(value:string|undefined):boolean{
  return value?.trim().toLowerCase()!=='false'&&value?.trim()!=='0';
}

export function responseSeconds(milliseconds:number):string{
  return new Intl.NumberFormat('fa-IR',{maximumFractionDigits:1}).format(Math.max(0,milliseconds)/1000)+' ثانیه';
}

export const showResponseTimer=responseFeatureEnabled(process.env.NEXT_PUBLIC_SHOW_RESPONSE_TIMER);
export const showCitations=responseFeatureEnabled(process.env.NEXT_PUBLIC_SHOW_CITATIONS);

const waitingStages=[
  {afterMs:0,label:'در حال بررسی سؤال'},
  {afterMs:2000,label:'جمع‌آوری منابع معتبر'},
  {afterMs:5000,label:'جمع‌بندی پاسخ'},
  {afterMs:8500,label:'آماده‌سازی برای ارائه'},
] as const;

export function responseWaitingLabel(elapsedMs:number):string{
  return (waitingStages.findLast(stage=>stage.afterMs<=elapsedMs)??waitingStages[0]).label;
}

export function trackResponseWaiting(started:number,onChange:(label:string)=>void):()=>void{
  const elapsedMs=Math.max(0,Date.now()-started);
  onChange(responseWaitingLabel(elapsedMs));
  const timers=waitingStages.filter(stage=>stage.afterMs>elapsedMs)
    .map(stage=>setTimeout(()=>onChange(stage.label),stage.afterMs-elapsedMs));
  return ()=>timers.forEach(timer=>clearTimeout(timer));
}
