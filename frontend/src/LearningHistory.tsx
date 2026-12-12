import {useState} from 'react';
import {japanDateTime} from './time';
import type {LearningEvent,Profile} from './api';
import ValueAnalysisReport from './ValueAnalysisReport';
import {learning,timeline,timestamp} from './learningTimeline';
const number=(v:unknown)=>typeof v==='number'&&Number.isFinite(v)?String(v):'データなし';
const date=(s:string)=>japanDateTime(s);
const kind=(e:LearningEvent)=>e.evidence.kind==='affirmation'?'私っぽい':e.evidence.kind==='correction'?'訂正':'以前の学習';
export function LearningChange({before,after}:{before:Profile|null;after:Profile}){
  const a=learning(before),b=learning(after),same=(before?.learning_version||'legacy-1')===(after?.learning_version||'legacy-1');
  if(b===null)return <span>学習度：データなし（0%とは異なります）</span>;
  if(a===null)return <span>学習度：{b}%（保存された前値なし）</span>;
  return <span>学習度 {a}% → {b}%{same?`（${b-a>=0?'+':''}${(b-a).toFixed(2)}ポイント）`:'（算式変更・増減比較なし）'}</span>;
}
export default function LearningHistory({events,value,current}:{events:LearningEvent[];value:string;current?:Profile}){
  const [selected,setSelected]=useState<string|null>(null);
  const {rows,points,segments,total}=timeline(events,value);
  const kindGroup=(r:typeof rows[number])=>{const c=r.members.filter(e=>e.evidence.kind==='correction').length,a=r.members.filter(e=>e.evidence.kind==='affirmation').length;return r.members.length===1?kind(r.event):`訂正 ${c}件・私っぽい ${a}件`};
  const label=(r:typeof rows[number])=>r.confirmed?`第${r.number}回`:`旧記録${r.recordNumber}（確定回数不明）`;
  const when=(r:typeof rows[number])=>Number.isFinite(r.time)?date(new Date(r.time).toISOString()):'日時の記録なし';
  const position=(r:typeof rows[number])=>r.number;
  const start=points.length?position(points[0]):0,end=points.length?position(points.at(-1)!):0;
  const xy=(r:typeof points[number])=>`${45+(end===start?150:300*(position(r)-start)/(end-start))},${140-(r.learning??0)*1.1}`;
  const chosen=rows.find(r=>r.id===selected);
  const currentValue=learning(current),latest=points.at(-1),missing=rows.filter(r=>r.learning===null);
  const inspect=(e:LearningEvent)=><div className="learning-event-detail"><p>{date(e.created_at)} · {kind(e)}</p><p>{e.evidence.text}</p><p>評点 {number(e.before?.score)} → {number(e.after?.score)}</p><p><LearningChange before={e.before} after={e.after}/></p>{!e.active&&<p>この根拠は後の訂正に置き換えられています。</p>}<ValueAnalysisReport value={value} before={e.before} after={e.after} report={e.report}/></div>;
  const inspectGroup=(r:typeof rows[number])=><><p>{label(r)} · {when(r)} · {kindGroup(r)}</p>{r.complete&&r.after?<><p>評点 {number(r.before?.score)} → {number(r.after.score)}</p><p><LearningChange before={r.before} after={r.after}/></p></>:<p>途中の更新との連続性を確認できないため、まとめた前後値はデータなしです。以下の個別保存値を確認してください。</p>}{r.members.map(e=><div key={e.source_id}>{inspect(e)}</div>)}</>;
  return <section className="panel learning-history"><h2>{value}の学習度の推移</h2><p className="fine">保存済みの学習度のみ。青：根拠の蓄積度 ／ 茶：旧指標。算式変更や欠損をまたいで線をつなぎません。 各学習時に全価値観の状態を保存するため、この項目に変化がないイベントも含みます。</p>
    <p className="fine">学習確定1回を1イベントとして表示します。全10価値観の監査記録を10回とは数えません。</p>{rows.some(r=>!r.confirmed)&&<p className="fine">確定操作IDが未記録の旧履歴は、一覧で確認できます。確定回数には推測で含めません。</p>}
    {current&&<p>現在の保存値：{currentValue===null?'データなし':`${currentValue}%`}</p>}
    {!points.length?<p>表示できる保存済み履歴はありません（確定回数の記録なし）。</p>:<>
      <svg role="img" aria-label={`${value}の保存済み学習度の時系列グラフ`} viewBox="0 0 380 190" className="learning-timeline">
        <path d="M45 30V140H350" fill="none" stroke="currentColor"/>{[0,50,100].map(v=><g key={v}><text x="2" y={144-v*1.1} fontSize="11">{v}%</text><path d={`M45 ${140-v*1.1}H350`} fill="none" stroke="#e4e8ee"/></g>)}
        {segments.map((segment,i)=><g key={i} fill={segment[0].version==='evidence-coverage-2'?'#244e62':segment[0].version==='legacy-1'?'#946a28':'#737b88'} stroke={segment[0].version==='evidence-coverage-2'?'#244e62':segment[0].version==='legacy-1'?'#946a28':'#737b88'}>{segment.length>1&&<polyline data-series={segment[0].version} points={segment.map(xy).join(' ')} fill="none" strokeWidth="2"/>}{segment.map(r=><g key={r.id} role="button" tabIndex={0} aria-label={`${label(r)} ${when(r)} ${kindGroup(r)} ${r.learning}%`} onClick={()=>setSelected(r.id)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();setSelected(r.id)}}}><circle data-event-number={r.number} data-learning={r.learning} cx={xy(r).split(',')[0]} cy={xy(r).split(',')[1]} r="5"/><title>{`${label(r)} ${when(r)}：${r.learning}%`}</title></g>)}</g>)}
        {[...new Set(points.length<=8?points.map(r=>r.number):[points[0]?.number,points[Math.floor(points.length/2)]?.number,points.at(-1)?.number])].filter((n):n is number=>n!==undefined).map(n=><text key={n} x={45+(end===start?150:300*(n-start)/(end-start))} y="165" textAnchor="middle" fontSize="11">{n}</text>)}<text x="195" y="185" textAnchor="middle" fontSize="11">学習回数（全{total}イベント）</text>
      </svg><label className="learning-event-picker">学習イベントを選択<select aria-label="学習イベントを選択" value={chosen?String(rows.indexOf(chosen)):''} onChange={e=>setSelected(e.target.value===''?null:rows[Number(e.target.value)].id)}><option value="">点または一覧から選ぶ</option>{rows.map(r=><option key={r.id} value={rows.indexOf(r)}>{label(r)} · {when(r)} · {kindGroup(r)} · {r.learning===null?'データなし':`${r.learning}%`}</option>)}</select></label>
    </>}
    {latest&&current&&currentValue!==null&&(current.learning_version||'legacy-1')===latest.version&&currentValue!==latest.learning&&<p role="status">現在値と最新の保存済み履歴が一致していません。履歴のない値を補完せず表示しています。</p>}
    {points.length>0&&points.every(r=>r.learning===0)&&<p>この価値観の記録は実際に0%です。未記録の値を0%に置き換えたものではありません。他の価値観の学習結果とは区別します。</p>}
    {missing.length>0&&<p>学習度データなし：{missing.length}件。グラフの0%には変換していません。</p>}
    {chosen&&<section aria-label="選択した学習イベント"><h3>選択した学習イベント</h3>{inspectGroup(chosen)}</section>}
    <details className="learning-event-list"><summary>学習イベント一覧（{rows.length}件）</summary>{rows.slice().reverse().map(r=><details key={r.id}><summary>{label(r)} · {when(r)} · {kindGroup(r)} · {r.learning===null?'データなし':`${r.learning}%`}</summary>{inspectGroup(r)}</details>)}</details>
  </section>;
}
