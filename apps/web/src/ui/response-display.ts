export type WaitingStageSeconds=readonly [number,number,number,number];

const defaultStageSeconds:WaitingStageSeconds=[0,6,16,30];
const waitingLabels=[
  'در حال بررسی سؤال',
  'جمع‌آوری منابع معتبر',
  'جمع‌بندی پاسخ',
  'آماده‌سازی برای ارائه',
] as const;

export type ResponseDisplaySettings={
  showCitations:boolean;
  showDuration:boolean;
  stageSeconds:WaitingStageSeconds;
};

export function readResponseDisplaySettings(env:Readonly<Record<string,string|undefined>>={}):ResponseDisplaySettings{
  const parts=env.UI_WAITING_STAGE_SECONDS?.split(',')??[];
  const [first,second,third,fourth]=parts.map(part=>Number(part.trim()));
  const stageSeconds:WaitingStageSeconds=parts.length===4&&parts.every(part=>part.trim()!=='')&&
    first===0&&first<second&&second<third&&third<fourth&&fourth*1000<=2147483647
    ?[first,second,third,fourth]:defaultStageSeconds;
  return {
    showCitations:env.UI_SHOW_RESPONSE_CITATIONS?.trim().toLowerCase()==='true',
    showDuration:env.UI_SHOW_RESPONSE_DURATION?.trim().toLowerCase()==='true',
    stageSeconds,
  };
}

export function responseSeconds(milliseconds:number):string{
  return new Intl.NumberFormat('fa-IR',{maximumFractionDigits:1}).format(Math.max(0,milliseconds)/1000)+' ثانیه';
}

export function responseWaitingLabel(elapsedMs:number,stageSeconds:WaitingStageSeconds):string{
  return waitingLabels[Math.max(0,stageSeconds.findLastIndex(seconds=>seconds*1000<=elapsedMs))];
}

export function trackResponseWaiting(started:number,stageSeconds:WaitingStageSeconds,onChange:(label:string)=>void):()=>void{
  const elapsedMs=Math.max(0,Date.now()-started);
  onChange(responseWaitingLabel(elapsedMs,stageSeconds));
  const timers=stageSeconds.flatMap((seconds,index)=>{
    const remainingMs=seconds*1000-elapsedMs;
    return remainingMs>0?[setTimeout(()=>onChange(waitingLabels[index]),Math.ceil(remainingMs))]:[];
  });
  return ()=>timers.forEach(timer=>clearTimeout(timer));
}
