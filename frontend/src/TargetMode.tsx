export type Mode='off'|'normal'|'onishi';
const labels={off:'未選択',normal:'通常',onishi:'大西コルク'};
export function nextMode(mode:Mode):Mode{return mode==='off'?'normal':mode==='normal'?'onishi':'off'}
export default function TargetMode({userId,value,onChange,disabled=false}:{userId:string;value:Mode;onChange:(value:Mode)=>void;disabled?:boolean}){
 return <button type="button" role="checkbox" aria-checked={value==='off'?false:value==='onishi'?'mixed':true} aria-label={`${userId}の事前生成：${labels[value]}`} className={`target-mode ${value}`} disabled={disabled} onClick={()=>onChange(nextMode(value))}><span aria-hidden="true" className="target-check">{value==='off'?'':'✓'}</span><span>{labels[value]}</span></button>;
}
