import {Fragment} from 'react';
import {japanDateTime} from './time';
import type {BatchResult,BatchValue,Feedback} from './api';
import {LearningChange} from './LearningHistory';
import ValueAnalysisReport from './ValueAnalysisReport';
const numeric=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v);
const format=(v:number)=>new Intl.NumberFormat('ja-JP',{maximumFractionDigits:2}).format(v);
function Metric({before,after,delta,learning=false,comparable=true}:{before?:number;after?:number;delta:number|null;learning?:boolean;comparable?:boolean}){
  return <><span className="metric-values">{numeric(before)?format(before)+(learning?'%':''):'前値なし'} → {numeric(after)?format(after)+(learning?'%':''):'未確認'}</span><span className="metric-delta">{learning&&!comparable&&numeric(before)&&numeric(after)?'算式変更・増減比較なし':delta===null?'比較できません':delta===0?'変化なし':`${delta>0?'+':'−'}${format(Math.abs(delta))}${learning?'pt':''}`}</span></>;
}
function Changes({rows}:{rows:BatchValue[]}){
  return <table className="learning-results-table"><thead><tr><th scope="col">価値観</th><th scope="col">評点</th><th scope="col">学習度</th></tr></thead><tbody>{rows.map(r=><Fragment key={r.value}><tr><th scope="row">{r.value}</th>{r.complete_chain?<><td><Metric before={r.before?.score} after={r.after?.score} delta={r.score_delta}/></td><td><Metric before={r.before?.learning} after={r.after?.learning} delta={r.learning_delta} learning comparable={r.learning_comparable}/></td></>:<td colSpan={2}>{r.note}</td>}</tr><tr className="value-report-row"><td colSpan={3}><details className="value-report-disclosure"><summary>{r.value}の詳細</summary>{r.event_updates.map((e,i)=><section key={e.source_id||i}><p>{japanDateTime(e.created_at)}</p><ValueAnalysisReport value={r.value} before={e.before} after={e.after} report={e.report}/></section>)}</details></td></tr></Fragment>)}</tbody></table>;
}
export default function LearningResult({result:r,events}:{result?:BatchResult|null;events:Feedback[]}){
  if(!r)return <section className="learning-result"><h3>今回の学習結果</h3><p>学習結果の保存記録をまだ取得できません。</p></section>;
  const unchanged=r.values.filter(v=>v.score_delta===0&&v.learning_delta===0),changed=r.values.filter(v=>v.changed),unknown=r.values.filter(v=>!v.changed&&!unchanged.includes(v));
  const rag=r.rag_state==='not_applicable'?'対象外（業務原文は別管理）':r.rag_state==='completed'?'反映済み':r.rag_state==='failed'?'失敗・再試行可能':r.rag_state==='blocked'?'未反映・分析の再試行待ち':'処理中';
  return <section className="learning-result" aria-label="今回の学習結果"><h3>今回の学習結果</h3><p className="result-counts">訂正 {r.counts.corrections}件・肯定 {r.counts.affirmations}件 ／ 分析完了 {r.counts.analysis_completed}/{r.counts.total}件</p><p role="status">{r.analysis_state==='processing'?'価値観分析は未完了です。以下は保存を確認できた分の結果です。':r.analysis_state==='failed'?'価値観分析に失敗した発言があります。保存済みの評価は保持されています。':r.analysis_state==='knowledge_only'?'人物モデル・価値観分析は対象外です。原文は保存済みで、業務ノウハウの整理は管理者が別途行います。':r.analysis_state==='completed'?'価値観分析が完了しました。':'価値観分析の完了状態を確認できません。'}</p>
    {r.update_state==='not_recorded'?<p>価値観更新の保存記録はありません。RAGへの保存完了だけで評点が更新されたとは扱いません。</p>:r.update_state==='waiting'?<p>価値観更新の保存記録はまだありません。</p>:<><p className="fine">今回の{r.compared_events}発言について保存された更新前・更新後の値を比較しています。</p>{changed.length>0&&<Changes rows={changed}/>} {unknown.length>0&&<><p className="fine">前値や比較条件を確認できない項目</p><Changes rows={unknown}/></>}{unchanged.length===r.values.length&&r.values.length>0&&<p>更新記録は保存されましたが、評点・学習度の数値に変化はありません。</p>}{unchanged.length>0&&<details><summary>変化のなかった価値観（{unchanged.length}項目）</summary><Changes rows={unchanged}/></details>}</>}
    <h3>今回AIが学んだこと</h3>{r.learned_points.length?<><ul>{r.learned_points.slice(0,3).map((text,i)=><li key={i}>{text}</li>)}</ul>{r.learned_points.length>3&&<details><summary>ほかの判断傾向（{r.learned_points.length-3}件）</summary><ul>{r.learned_points.slice(3).map((text,i)=><li key={i}>{text}</li>)}</ul></details>}<p className="fine">保存済みの分析結果を表示しています。</p></>:<p>表示できる保存済みの判断傾向はありません。</p>}
    <p className="fine">RAGへの記憶保存：{rag}。価値観の数値更新とは別の処理です。</p>
    <details className="learning-result-evidence"><summary>今回の根拠・発言別の処理状態</summary>{events.map(e=><div key={e.id}><h3>{e.kind==='affirmation'?'私っぽい':'訂正'}</h3><p>{e.text}</p>{e.reason&&<p>本人の理由：{e.reason}</p>}<p>分析：{e.analysis_status==='done'?'完了':e.analysis_status==='failed'?'失敗':'未完了'} ／ 記憶：{e.rag_status==='done'?'反映済み':e.rag_status==='failed'?'失敗':'未完了'}</p>{e.analysis?.summary&&<p>{e.analysis.summary}</p>}{Boolean(e.updates?.length)&&<details><summary>この発言による価値観の更新記録</summary>{e.updates?.map(u=><div key={u.value}><strong>{u.value}</strong><LearningChange before={u.before} after={u.after}/></div>)}</details>}</div>)}</details>
  </section>;
}
