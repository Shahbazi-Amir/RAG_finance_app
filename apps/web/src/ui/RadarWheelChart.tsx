type Axis={id:string;label:string;domain?:string;score:number};
export type RadarResult={
  axes:Axis[];
  max:number;
  domains:{label:string;score:number}[];
  strongest:string[];
  weakest:string[];
};

const number=new Intl.NumberFormat('fa-IR',{maximumFractionDigits:2});

export function RadarWheelChart({result,title}:{result:RadarResult;title:string}){
  const {axes,max,domains,strongest,weakest}=result;
  const point=(index:number,radius:number)=>{
    const angle=Math.PI/2+index*2*Math.PI/axes.length;
    return [210+radius*Math.cos(angle),210-radius*Math.sin(angle)];
  };
  const ring=(radius:number)=>axes.map((_,index)=>point(index,radius).join(',')).join(' ');
  return <figure dir="rtl" style={{margin:0}}>
    <svg role="img" aria-label={title} viewBox="0 0 420 420"
      style={{width:'100%',maxWidth:540,height:'auto',display:'block',marginInline:'auto'}}>
      {Array.from({length:5},(_,i)=><polygon key={i} points={ring(30*(i+1))}
        fill="none" stroke="currentColor" strokeOpacity=".24"/>)}
      {axes.map((axis,i)=>{
        const [x,y]=point(i,150),[lx,ly]=point(i,axes.length>6?169:175);
        return <g key={axis.id}>
          <line x1="210" y1="210" x2={x} y2={y} stroke="currentColor" strokeOpacity=".2"/>
          <text x={lx} y={ly} textAnchor="middle" dominantBaseline="middle" fill="currentColor" fontSize="12">
            {axes.length>6?number.format(i+1):axis.label}
          </text>
        </g>;
      })}
      <polygon points={axes.map((axis,i)=>point(i,150*axis.score/max).join(',')).join(' ')}
        fill="#0d9488" fillOpacity=".23" stroke="#0f766e" strokeWidth="2"/>
      {axes.map((axis,i)=>{
        const [x,y]=point(i,150*axis.score/max);
        const domain=axis.domain??axis.label;
        const strong=strongest.includes(domain),weak=weakest.includes(domain);
        return <circle key={axis.id} cx={x} cy={y} r={strong!==weak?4:3}
          fill={weak&&!strong?'#b45309':strong&&!weak?'#047857':'#0f766e'}>
          <title>{axis.label}، {number.format(axis.score)}</title>
        </circle>;
      })}
    </svg>
    <dl className="coach-metrics">
      {domains.map(domain=><div key={domain.label}><dt>{domain.label}</dt>
        <dd><bdi>{number.format(domain.score)} / {number.format(max)}</bdi></dd></div>)}
    </dl>
    <p>قوی‌ترین حوزه‌ها · {strongest.join('، ')}</p>
    <p>ضعیف‌ترین حوزه‌ها · {weakest.join('، ')}</p>
    {axes.length>6&&<details><summary>امتیاز هر سؤال</summary>
      <ol>{axes.map(axis=><li key={axis.id}><bdi>{number.format(axis.score)} / {number.format(max)}</bdi></li>)}</ol>
    </details>}
  </figure>;
}
