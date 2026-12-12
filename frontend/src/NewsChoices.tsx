import {useState} from 'react';

export type Candidate={main_issue:string;gradient_opinions:string[];alternative_perspectives:{perspective:string;opinion:string}[];is_fallback?:boolean;left_label?:string;right_label?:string;generation_version?:string;axis_positions?:number[];opinion_ids?:string[];self_check?:Record<string,boolean>};
export const RATINGS=['合っている','一部合っている','違う','判断できない'];
export const REASONS=['特にない・わからない','重視することが違う','状況によって判断が変わる','私の考えを誤解している','その他'];
const distinct=(values:string[])=>new Set(values.map(v=>v.normalize('NFKC').replace(/[\s。、！!？?]/g,''))).size===values.length;
// Match opinion_structure.uses_axis for saved candidates. Never imply an axis for legacy/fallback data.
export function usesAxis(c:Candidate){
  const texts=[...c.gradient_opinions,...c.alternative_perspectives.map(p=>p.opinion)];
  const valid=(v:unknown):v is string=>typeof v==='string'&&Boolean(v.trim());
  return c.generation_version==='axis_v2'&&c.is_fallback===false&&valid(c.main_issue)&&c.gradient_opinions.length===7&&c.alternative_perspectives.length===3&&texts.every(valid)&&distinct(texts)&&valid(c.left_label)&&valid(c.right_label)&&distinct([c.left_label,c.right_label])&&JSON.stringify(c.axis_positions)==='[1,2,3,4,5,6,7]'&&JSON.stringify(c.opinion_ids)===JSON.stringify(Array.from({length:10},(_,i)=>String(i+1)))&&c.alternative_perspectives.every(p=>valid(p.perspective))&&distinct(c.alternative_perspectives.map(p=>p.perspective))&&['natural_axis','ordered','distinct'].every(k=>c.self_check?.[k]===true);
}

export default function NewsChoices({candidates:c,selected,onSelect,disabled}:{candidates:Candidate;selected:string;onSelect:(id:string)=>void;disabled:boolean}){
  const [position,setPosition]=useState(4),[preview,setPreview]=useState('');
  const axis=usesAxis(c),options=[...c.gradient_opinions,...c.alternative_perspectives.map(p=>p.opinion)];
  function card(i:number){const id=String(i+1);return <button type="button" className="news-choice" key={id} aria-label={`意見 ${id} を開く`} aria-pressed={selected===id} onClick={()=>setPreview(id)} disabled={disabled}><span>{selected===id?'✓ 選択中 · ':''}意見 {id}{axis&&i>=7?' · 別視点':''}</span><p>{options[i]}</p></button>}
  return <fieldset className="news-choices" disabled={disabled}><legend>あなたの考えに近い意見は？（必須）</legend><h2>{c.main_issue}</h2>
    {axis?<><div className="news-axis-labels"><span>1 · {c.left_label}</span><span>7 · {c.right_label}</span></div><label className="news-range-label" htmlFor="opinion-position">意見の位置 · {position} / 7</label><input id="opinion-position" className="news-range" aria-label="意見の位置" aria-valuetext={`意見 ${position}：${options[position-1]}`} type="range" min="1" max="7" step="1" value={position} onChange={e=>setPosition(Number(e.target.value))}/><div className="news-axis-ticks" aria-hidden="true">{[1,2,3,4,5,6,7].map(n=><span key={n}>{n}</span>)}</div><div className="news-choice-preview"><span className="fine">この位置の意見 · {position} / 7</span><p>{options[position-1]}</p><button type="button" className="primary full" onClick={()=>onSelect(String(position))}>この意見を選ぶ</button></div><p className="fine">スライダーを動かしただけでは選択は変わりません。</p><details className="news-alternatives"><summary>別の視点から選ぶ（8〜10）</summary>{c.alternative_perspectives.map((p,i)=><button type="button" className="news-alternative full" key={i} aria-pressed={selected===String(i+8)} onClick={()=>onSelect(String(i+8))}><strong>{selected===String(i+8)?'✓ ':''}意見 {i+8} · {p.perspective}</strong><p>{p.opinion}</p></button>)}</details></>:<><p className="fine">独立した10意見です。番号は強さや段階を表しません。候補を開いて全文を確認し、選んでください。</p><div className="news-choice-grid" aria-label="意見1から9">{options.slice(0,9).map((_,i)=>card(i))}</div><div className="news-tenth">{card(9)}</div>{preview&&<div className="news-choice-preview"><span className="fine">意見 {preview} · 全文</span><p>{options[Number(preview)-1]}</p><button type="button" className="primary full" onClick={()=>onSelect(preview)}>この意見を選ぶ</button></div>}</>}
    <button type="button" className="news-none full" aria-pressed={selected==='none'} onClick={()=>onSelect('none')}>該当する意見がない</button>
    <div className="news-selection" role="status">{selected?selected==='none'?'✓ 該当する意見がない':<>✓ 意見 {selected} を選択中{axis&&Number(selected)<=7&&selected!==String(position)&&'（位置を変えただけでは選択は変わりません）'}<p>{options[Number(selected)-1]}</p></>:'まだ意見を選んでいません。'}</div>
  </fieldset>;
}
