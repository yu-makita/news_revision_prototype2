import {Fragment,useState} from 'react';
import {savedTime} from './time';
import {LearningChange} from './LearningHistory';
import {activeCorrection} from './feedbackState';
import type {Conversation,Correction} from './api';

const DEFAULT_AVATAR='/avatar-default.svg';

// Only same-origin images are currently allowed by the application's CSP.
// A future profile can supply avatar_url without changing message storage.
export function avatarSource(value?:string|null){
  if(!value)return DEFAULT_AVATAR;
  try{
    const origin=globalThis.location?.origin||'http://localhost';
    const url=new URL(value,origin);
    return url.origin===origin&&['http:','https:'].includes(url.protocol)&&!url.username&&!url.password?url.pathname+url.search:DEFAULT_AVATAR;
  }catch{return DEFAULT_AVATAR}
}

function OpponentIcon({url}:{url?:string|null}){
  const source=avatarSource(url);
  const [failed,setFailed]=useState<string|null>(null);
  return <img className="chat-avatar" src={failed===source?DEFAULT_AVATAR:source} alt="相手の分身AIのアイコン" width="32" height="32" referrerPolicy="no-referrer" onError={()=>setFailed(source)}/>;
}

export function orderedCorrections(corrections:Correction[],turn:number){
  // Stable ordering also keeps server order when legacy timestamps are missing/equal.
  return corrections.filter(c=>c.turn_index===turn).slice().sort((a,b)=>{
    const left=savedTime(a.created_at)?.getTime()??NaN,right=savedTime(b.created_at)?.getTime()??NaN;
    return Number.isFinite(left)&&Number.isFinite(right)?left-right:0;
  });
}

function CorrectionRecord({correction:c}:{correction:Correction}){
  return <div className="saved-correction" data-correction-id={c.id}>
    <p className="record-text">{c.text}</p>
    {c.reason&&<p>理由：{c.reason}</p>}
    <p>{c.analysis_status==='done'?c.learned:c.analysis_status==='failed'?'訂正は保存済みです。分析の再試行が必要です。':'訂正は保存済みです。AIが分析しています。'}</p>
    <p>記憶への反映：{c.rag_status==='done'?'反映済み':c.rag_status==='failed'?'再試行待ち':'処理待ち'}</p>
    {c.updates.filter(u=>u.before?.score!==u.after.score||u.before?.learning!==u.after.learning).map(u=><p className="value-change" key={u.value}>{u.value} · スコア {u.before?.score??'—'} → {u.after.score} / <LearningChange before={u.before} after={u.after}/></p>)}
  </div>;
}

export default function ChatThread({conversation,onEdit,onAffirm,onRevise,disabled=false,generationDisabled=false}:{conversation:Conversation;onEdit:(turn:number)=>void;onAffirm?:(id:string)=>void;onRevise?:(id:string)=>void;disabled?:boolean;generationDisabled?:boolean}){
  return <div className="chat" aria-label={`AI同士の${conversation.messages.length}発言`}>
    {conversation.messages.map((m,index)=>{
      const own=m.speaker==='avatar';
      const corrections=own&&(!m.id||m.id===`${conversation.id}:${m.turn_index}`)?orderedCorrections(conversation.corrections,m.turn_index):[];
      const latest=corrections.at(-1);
      const feedback=(conversation.feedback||[]).filter(f=>f.message_id===m.id);
      const confirmed=feedback.filter(f=>f.state==='confirmed').at(-1);
      const corrected=feedback.filter(f=>f.state==='confirmed'&&f.kind==='correction').at(-1);
      const pending=feedback.filter(f=>f.state==='draft').at(-1);
      const correction=m.id?activeCorrection(conversation,m.id):undefined,use=correction?conversation.revision_uses?.[correction.id]:undefined;
      const saving=pending?.client_status==='saving';
      const consecutive=index>0&&conversation.messages[index-1].speaker===m.speaker;
      return <Fragment key={m.id||m.turn_index}><div className={`turn ${m.speaker}${consecutive?' consecutive':''}`} data-turn-index={m.turn_index}>
        {!own&&<OpponentIcon url={conversation.opponent.avatar_url}/>}
        <div className="turn-content">
          {!consecutive&&<div className="speaker">{own?'あなたの分身AI':conversation.opponent.name}</div>}
          <div className={`bubble${latest||corrected||pending?.kind==='correction'?' corrected':''}`}>
            {pending?.kind==='correction'?<><span className="correction-label">{pending.client_status==='saving'?'訂正を保存中':'訂正保存済み'} · 学習未確定</span><del className="original-text">{m.text}</del><p className="corrected-text" data-correction-id={pending.id}>{pending.text}</p></>:pending?.kind==='affirmation'?<>{pending.text!==m.text?<><del className="original-text">{m.text}</del><p className="corrected-text">{pending.text}</p></>:m.text}</>:confirmed?.kind==='affirmation'?<><span className="correction-label">私っぽい · 承認済み</span>{corrected&&corrected.text!==m.text&&<del className="original-text">{m.text}</del>}<p className={corrected?'corrected-text':undefined}>{confirmed.text}</p></>:confirmed?.kind==='correction'?<><span className="correction-label">訂正済み</span><del className="original-text">{m.text}</del><p className="corrected-text" data-correction-id={confirmed.id}>{confirmed.text}</p></>:latest?<><span className="correction-label">訂正済み</span><del className="original-text" aria-label="訂正前のAI発言">{m.text}</del><p className="corrected-text" data-correction-id={latest.id}>{latest.text}</p><details className="correction-details"><summary>理由・学習結果・訂正履歴（{corrections.length}件）</summary>{corrections.slice().reverse().map(c=><CorrectionRecord key={c.id} correction={c}/>)}</details></>:m.text}
            {own&&<div className="bubble-actions">{own&&onAffirm&&m.id&&<button className="correct-button" disabled={disabled||pending?.kind==='affirmation'||(!pending&&confirmed?.kind==='affirmation')} aria-pressed={pending?.kind==='affirmation'||confirmed?.kind==='affirmation'} onClick={()=>onAffirm(m.id!)}>私っぽい</button>}
          {own&&<button aria-label={latest||confirmed?.kind==='correction'?'もう一度訂正':'発言を訂正'} disabled={disabled||saving} className="correct-button" onClick={()=>onEdit(m.turn_index)}>✎ 訂正</button>}</div>}
          </div>
          {pending?.kind==='affirmation'&&<p className="fine" role="status">私っぽい · {saving?'保存中':'学習未確定'}</p>}{confirmed&&!confirmed.legacy&&<details className="correction-details"><summary>理由・学習結果・訂正履歴（{feedback.filter(f=>f.state==='confirmed').length}件）</summary>{feedback.filter(f=>f.state==='confirmed').slice().reverse().map(f=><CorrectionRecord key={f.id} correction={{id:f.id,turn_index:m.turn_index,text:f.text,reason:f.reason,created_at:'',analysis_status:f.analysis_status,rag_status:f.rag_status,learned:f.analysis?.summary||'',updates:f.updates||[]}}/>)}</details>}


        </div>
      </div>{(pending?.kind==='correction'||corrected)&&onRevise&&m.id&&<section className="message-update" data-message-turn={m.turn_index}><strong>{pending?.client_status==='saving'?'訂正を保存中':'✓ 訂正を保存しました'}</strong><p className="fine">この訂正をもとに続きの会話を更新できます。{pending?.kind==='correction'?'AIへの学習反映は未確定です。':''}</p><button className="primary full" disabled={disabled||generationDisabled||Boolean(use)} onClick={()=>onRevise(m.id!)}>ここからの会話の更新</button>{use&&<p className="fine" role="status">{use.status==='running'?'会話を更新しています。':use.status==='done'?'この訂正からの会話更新は実行済みです。':'会話の更新に失敗しました。元の会話と訂正は保存されています。'} 新しい訂正を保存すると、再び更新できます。</p>}</section>}</Fragment>;
    })}
  </div>;
}
