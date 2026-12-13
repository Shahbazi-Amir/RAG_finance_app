type Axis={id:string;label:string;domain?:string;score:number};
export type RadarResult={
  axes:Axis[];
  max:number;
  domains:{label:string;score:number}[];
  strongest:string[];
  weakest:string[];
};

const number=new Intl.NumberFormat('fa-IR',{maximumFractionDigits:2});

export function RadarWheelChart({result,title,compact=false,showPercent=false}:{result:RadarResult;title:string;compact?:boolean;showPercent?:boolean}){
  const {axes,max,domains,strongest,weakest}=result;
  const edge=showPercent?(compact?114:130):compact&&axes.length<=6?120:150;
  const point=(index:number,radius:number)=>{
    const angle=Math.PI/2+index*2*Math.PI/axes.length;
    return [210+radius*Math.cos(angle),210-radius*Math.sin(angle)];
  };
  const ring=(radius:number)=>axes.map((_,index)=>point(index,radius).join(',')).join(' ');
  return <figure dir="rtl" className={compact?'radar-compact':undefined} style={{margin:0}}>
    <svg role="img" aria-label={title} viewBox="0 0 420 420"
      style={{width:'100%',maxWidth:compact?220:540,maxHeight:compact?220:undefined,height:'auto',display:'block',marginInline:'auto'}}>
      {Array.from({length:5},(_,i)=><polygon key={i} points={ring(edge*(i+1)/5)}
        fill="none" stroke="currentColor" strokeOpacity=".24"/>)}
      {axes.map((axis,i)=>{
        const [x,y]=point(i,edge),[lx,ly]=point(i,axes.length>6?169:compact?151:175);
        return <g key={axis.id}>
          <line x1="210" y1="210" x2={x} y2={y} stroke="currentColor" strokeOpacity=".2"/>
          <text x={lx} y={ly} textAnchor="middle" dominantBaseline="middle" fill="currentColor"
            fontSize={showPercent?(compact?19:14):compact?19:12}>
            {showPercent?(()=>{
              const split=axis.label.lastIndexOf(' ');
              const wrap=compact||axis.label.length>16;
              const lines=wrap&&split>0?[axis.label.slice(0,split),axis.label.slice(split+1)]:[axis.label];
              lines.push(number.format(100*axis.score/max)+'٪');
              return lines.map((line,index)=><tspan key={index} x={lx} y={ly+20*(index-(lines.length-1)/2)}>{line}</tspan>);
            })():axes.length>6?number.format(i+1):compact?axis.label.split(' ').map((word,line,words)=>
              <tspan key={line} x={lx} y={ly+20*(line-(words.length-1)/2)}>{word}</tspan>):axis.label}
          </text>
        </g>;
      })}
      <polygon points={axes.map((axis,i)=>point(i,edge*axis.score/max).join(',')).join(' ')}
        fill="#0d9488" fillOpacity=".23" stroke="#0f766e" strokeWidth="2"/>
      {axes.map((axis,i)=>{
        const [x,y]=point(i,edge*axis.score/max);
        const domain=axis.domain??axis.label;
        const strong=strongest.includes(domain),weak=weakest.includes(domain);
        return <circle key={axis.id} cx={x} cy={y} r={strong!==weak?4:3}
          fill={weak&&!strong?'#b45309':strong&&!weak?'#047857':'#0f766e'}>
          <title>{axis.label}، {number.format(axis.score)}</title>
        </circle>;
      })}
    </svg>
    {!compact&&!showPercent&&<>
    <dl className="coach-metrics">
      {domains.map(domain=><div key={domain.label}><dt>{domain.label}</dt>
        <dd><bdi dir="ltr">{number.format(domain.score)} / {number.format(max)}</bdi></dd></div>)}
    </dl>
    <p>قوی‌ترین حوزه‌ها · {strongest.join('، ')}</p>
    <p>ضعیف‌ترین حوزه‌ها · {weakest.join('، ')}</p>
    {axes.length>6&&<details><summary>امتیاز هر سؤال</summary>
      <ol>{axes.map(axis=><li key={axis.id}><bdi dir="ltr">{number.format(axis.score)} / {number.format(max)}</bdi></li>)}</ol>
    </details>}
    </>}
  </figure>;
}
