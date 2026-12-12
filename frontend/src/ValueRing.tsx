import {VALUES,type Profile} from './api';
const colors=['#79b8ba','#7bb5d6','#b4a8db','#ce9cc3','#de9e9e','#dfb48a','#dbc77f','#b7c88d','#8ec4a7','#80bfb6'];
const point=(r:number,a:number)=>[200+r*Math.cos(a),200+r*Math.sin(a)];
function sector(inner:number,outer:number,a:number,b:number){return `M${point(outer,a)} A${outer},${outer} 0 0 1 ${point(outer,b)} L${point(inner,b)} A${inner},${inner} 0 0 0 ${point(inner,a)} Z`}
export default function ValueRing({profiles,selected,onSelect}:{profiles:Profile[];selected:string;onSelect:(v:string)=>void}){
  return <div className="values-visuals"><svg className="value-ring" viewBox="0 0 400 400" role="group" aria-label="Schwartzの10価値円環">
    {VALUES.map((value,i)=>{const a=-Math.PI/2+i*Math.PI/5+.014,b=a+Math.PI/5-.028,p=profiles.find(p=>p.value===value),pos=point(174,(a+b)/2);return <g key={value} role="button" tabIndex={0} aria-label={`${value}を選択`} aria-pressed={selected===value} onClick={()=>onSelect(value)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onSelect(value)}}}>
      <path d={sector(60,145,a,b)} fill="#edf0f4" stroke={selected===value?'#202938':'white'} strokeWidth={selected===value?3:1}/>
      {p&&<path d={sector(60,60+85*p.score/100,a,b)} fill={colors[i]}/>}
      <text x={pos[0]} y={pos[1]} textAnchor="middle" dominantBaseline="middle" fontSize="12" fontWeight={selected===value?700:400}>{value}</text>
    </g>})}<circle cx="200" cy="200" r="54" fill="white"/><text x="200" y="198" textAnchor="middle" fontSize="13">あなたの</text><text x="200" y="218" textAnchor="middle" fontSize="13">価値観</text>
  </svg><section className="value-learning-bars" aria-label="価値観の学習度"><h3>価値観の学習度</h3><ul>{VALUES.map((value,i)=>{const raw=profiles.find(p=>p.value===value)?.learning;const learning=typeof raw==='number'&&Number.isFinite(raw)&&raw>=0&&raw<=100?raw:null;return <li key={value}><button type="button" className={`value-learning-row${selected===value?' selected':''}`} aria-label={`${value}の学習度を選択`} aria-pressed={selected===value} onClick={()=>onSelect(value)}><span className="value-learning-name">{value}</span><span className="value-learning-track" aria-hidden="true"><span style={{width:`${learning??0}%`,background:colors[i]}}/></span><span className="value-learning-number">{learning===null?'データなし':`${learning}%`}</span></button></li>})}</ul></section></div>
}
