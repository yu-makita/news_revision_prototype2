import {useEffect,useRef,useState,type FormEvent,type ReactNode} from 'react';
import {api,type Config} from './api';

export type Options={genders:string[];occupations:(string|null)[];prefectures:string[];interests:string[];speech_styles:{id:string;label:string;example:string}[]};
const traits=[['extraversion','外向性'],['agreeableness','協調性'],['conscientiousness','勤勉性'],['emotionality','情動性'],['creativity','創造性']] as const;
export type RegistrationProfile={display_name:string;age:number|null;affiliation:string;position:string;gender:string;occupation:string|null;prefecture:string;interests:string[];big5:Record<string,number|null>;speech_style_id:string};
const initial=():RegistrationProfile=>({display_name:'',age:null,affiliation:'',position:'',gender:'未選択',occupation:'未選択',prefecture:'未選択',interests:[],big5:Object.fromEntries(traits.map(([k])=>[k,50])),speech_style_id:'neutral'});
const message=(e:unknown)=>e instanceof Error?e.message:'通信に失敗しました。時間をおいて再試行してください。';

function Registration({config,onBack,onStart}:{config:Config;onBack:()=>void;onStart:(uid:string,code?:string)=>Promise<void>}){
 const [options,setOptions]=useState<Options|null>(null),[profile,setProfile]=useState(initial),[occupation,setOccupation]=useState('未選択'),[custom,setCustom]=useState('');
 const [code,setCode]=useState(''),[confirmation,setConfirmation]=useState(''),[error,setError]=useState(''),[pending,setPending]=useState(false),[registered,setRegistered]=useState<string|null>(null);
 const request=useRef<{signature:string;id:string}|null>(null),sending=useRef(false);
 useEffect(()=>{const c=new AbortController();api<Options>('/registration-options','GET',undefined,c.signal).then(setOptions).catch(e=>{if(!c.signal.aborted)setError(message(e))});return()=>c.abort()},[]);
 function change(p:Partial<RegistrationProfile>){setProfile(old=>({...old,...p}))}
 async function submit(e:FormEvent){e.preventDefault();if(sending.current)return;if(config.login_mode==='code'&&code!==confirmation){setError('ログインコードが一致しません。');return}
  sending.current=true;setPending(true);setError('');const data={...profile,display_name:profile.display_name.trim(),occupation:occupation==='その他'?custom:occupation==='__none'?null:occupation};
  const signature=JSON.stringify([data,code]);if(request.current?.signature!==signature)request.current={signature,id:crypto.randomUUID()};
  try{const r=await api<{user_id:string}>('/register','POST',{profile:data,request_id:request.current.id,...(config.login_mode==='code'?{access_code:code}:{})});setRegistered(r.user_id);setProfile(initial());setCustom('');setConfirmation('');request.current=null}catch(e){setError(message(e))}finally{sending.current=false;setPending(false)}
 }
 async function start(){if(!registered||sending.current)return;sending.current=true;setPending(true);setError('');try{await onStart(registered,code)}catch(e){setError(message(e))}finally{sending.current=false;setPending(false)}}
 return <section className="auth public-access"><div className="panel"><h1>{registered?'登録が完了しました':'新規登録'}</h1>{error&&<p className="alert" role="alert">{error}</p>}
 {registered?<><p>あなたの参加者ID</p><p className="participant-id" role="status">{registered}</p><p>次回以降のログインにも使用します。メモやスクリーンショットで保存してください。</p><button className="primary full" disabled={pending||!navigator.onLine} onClick={()=>void start()}>{pending?'ログイン中…':'アプリの使用を開始する'}</button></>:!options?<p role="status">登録項目を読み込んでいます…</p>:<form onSubmit={e=>void submit(e)} autoComplete="off"><fieldset className="registration-fields" disabled={pending}>
 <p className="fine">参加者IDは登録後に発行されます。</p>
 <label>氏名・表示名（必須）<input required maxLength={80} placeholder="実名またはニックネーム" value={profile.display_name} onChange={e=>change({display_name:e.target.value})}/></label>
 <div className="registration-grid"><label>年齢（任意）<input type="number" min={0} max={130} step={1} value={profile.age??''} onChange={e=>change({age:e.target.value===''?null:Number(e.target.value)})}/></label><label>所属・部署（任意）<input maxLength={160} value={profile.affiliation} onChange={e=>change({affiliation:e.target.value})}/></label><label>役職・立場（任意）<input maxLength={80} value={profile.position} onChange={e=>change({position:e.target.value})}/></label></div>
 <label>性別（任意）<select aria-label="性別（任意）" value={profile.gender} onChange={e=>change({gender:e.target.value})}>{options.genders.map(v=><option key={v}>{v}</option>)}</select></label>
 <label>職業（任意）<select aria-label="職業（任意）" value={occupation} onChange={e=>setOccupation(e.target.value)}>{options.occupations.map(v=><option key={v??'__none'} value={v??'__none'}>{v??'回答しない'}</option>)}</select></label>
 {occupation==='その他'&&<label>職業を入力してください（任意）<input value={custom} maxLength={160} onChange={e=>setCustom(e.target.value)}/></label>}
 <label>居住地（任意）<select aria-label="居住地（任意）" value={profile.prefecture} onChange={e=>change({prefecture:e.target.value})}>{options.prefectures.map(v=><option key={v}>{v}</option>)}</select></label>
 <fieldset className="registration-interests"><legend>興味のある分野（任意）</legend>{options.interests.map(v=><label key={v}><input type="checkbox" checked={profile.interests.includes(v)} onChange={e=>change({interests:e.target.checked?[...profile.interests,v]:profile.interests.filter(x=>x!==v)})}/>{v}</label>)}</fieldset>
 <h2>Big Five（任意）</h2><p className="fine">BIG5-BASICのT得点（0〜100）を入力してください。未回答の場合は空欄にしてください。</p><div className="registration-traits">{traits.map(([key,label])=><label key={key}>{label}（任意）<input type="number" min={0} max={100} step={1} value={profile.big5[key]??''} onChange={e=>change({big5:{...profile.big5,[key]:e.target.value===''?null:Number(e.target.value)}})}/></label>)}</div>
 <fieldset className="registration-styles"><legend>あなたの普段の話し方に近いものを選んでください（必須）</legend>{options.speech_styles.map(style=><label key={style.id} className={profile.speech_style_id===style.id?'selected':''}><input type="radio" name="registration-style" value={style.id} checked={profile.speech_style_id===style.id} onChange={()=>change({speech_style_id:style.id})}/><span><strong>{style.label}</strong><small>{style.example}</small></span></label>)}</fieldset>
 {config.login_mode==='code'&&<><label>ログインコード（必須・12〜256文字）<input type="password" autoComplete="new-password" minLength={12} maxLength={256} required value={code} onChange={e=>setCode(e.target.value)}/></label><label>ログインコードの確認<input type="password" autoComplete="new-password" required value={confirmation} onChange={e=>setConfirmation(e.target.value)}/></label></>}
 <button className="primary full" disabled={pending||!navigator.onLine||!profile.display_name.trim()}>{pending?'登録中…':'登録する'}</button></fieldset></form>}
 <button className="quiet full" disabled={pending} onClick={onBack}>← ログイン画面に戻る</button></div></section>
}

function Recovery({onBack,onUse}:{onBack:()=>void;onUse:(uid:string)=>void}){
 const [name,setName]=useState(''),[age,setAge]=useState(''),[pending,setPending]=useState(false),[error,setError]=useState(''),[id,setId]=useState<string|null>(null);const sending=useRef(false);
 async function submit(e:FormEvent){e.preventDefault();if(sending.current)return;sending.current=true;setPending(true);setError('');setId(null);try{const r=await api<{status:string;user_id?:string;message?:string}>('/recover-id','POST',{display_name:name.trim(),age:Number(age)});if(r.status==='matched'&&r.user_id)setId(r.user_id);else setError(r.message||'登録情報を確認できませんでした。')}catch(e){setError(message(e))}finally{setName('');setAge('');sending.current=false;setPending(false)}}
 return <section className="auth public-access"><div className="panel"><h1>参加者IDの確認</h1><p>登録時に入力した氏名・表示名と年齢を入力してください。</p>{error&&<p className="alert" role="alert">{error}</p>}{id?<><p>登録情報が確認できました。</p><p className="participant-id" role="status">{id}</p><button className="primary full" onClick={()=>onUse(id)}>このIDをログイン画面に入力する</button></>:<form onSubmit={e=>void submit(e)} autoComplete="off"><label>氏名・表示名<input required maxLength={80} value={name} onChange={e=>setName(e.target.value)}/></label><label>年齢<input type="number" required min={0} max={130} step={1} value={age} onChange={e=>setAge(e.target.value)}/></label><button className="primary full" disabled={pending||!name.trim()||age===''||!navigator.onLine}>{pending?'確認中…':'参加者IDを確認する'}</button></form>}<p className="fine">氏名・年齢での照合は強い本人確認ではありません。確認できない場合や年齢を登録していない場合は、研究管理者へお問い合わせください。</p><button className="quiet full" disabled={pending} onClick={onBack}>← ログイン画面に戻る</button></div></section>
}

export default function PublicAccess({children,config,enabled,onStart,onUse}:{children:ReactNode;config:Config|null;enabled:boolean;onStart:(uid:string,code?:string)=>Promise<void>;onUse:(uid:string)=>void}){
 const [mode,setMode]=useState<'login'|'register'|'recover'>('login');
 if(!enabled||!config)return children;
 if(mode==='register')return <Registration config={config} onStart={onStart} onBack={()=>setMode('login')}/>;
 if(mode==='recover')return <Recovery onBack={()=>setMode('login')} onUse={id=>{onUse(id);setMode('login')}}/>;
 return <>{children}<div className="auth-links"><button className="quiet" onClick={()=>setMode('register')}>新規登録</button><button className="quiet" onClick={()=>setMode('recover')}>参加者IDをお忘れの方</button></div></>;
}
