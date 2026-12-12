import {useId,useState,type MouseEvent} from 'react';
import {usesAxis,type Candidate} from './NewsChoices';

export type Article={news_id:string;title:string;summary?:string;ai_summary?:string;category:string;url?:string;source?:string};
export function articleUrl(value?:string){try{const url=new URL(value||'');return ['http:','https:'].includes(url.protocol)&&!url.username&&!url.password?url.href:undefined}catch{return undefined}}

export function ArticleTitle({article}:{article:Article}){
  const url=articleUrl(article.url);
  return url?<a className="news-title-link" href={url} target="_blank" rel="noreferrer noopener" onClick={e=>e.stopPropagation()}>{article.title}</a>:<span className="news-title-text">{article.title}</span>;
}

export function ArticleCard({article,recommended,selected,disabled,onPreview}:{article:Article;recommended:boolean;selected:boolean;disabled:boolean;onPreview:()=>void}){
  function click(event:MouseEvent<HTMLElement>){if(!disabled&&!(event.target as HTMLElement).closest('a,button'))onPreview()}
  return <article className="news-choice news-article-choice" data-recommended={recommended} data-selected={selected} onClick={click}>
    <span>{recommended?'AIのおすすめ · ':''}{article.category}{selected&&<strong className="news-preview-mark">✓ 選択中</strong>}</span>
    <h3><ArticleTitle article={article}/></h3>
    <button type="button" className="news-preview-button" aria-label={`${article.title}を確認`} aria-pressed={selected} disabled={disabled} onClick={onPreview}>この記事を確認</button>
  </article>;
}

export function RecommendationReason({text}:{text?:string}){
  const [open,setOpen]=useState(false),id=useId();
  if(!text?.trim())return null;
  return <div className="news-recommendation-reason"><button type="button" className="quiet" aria-expanded={open} aria-controls={id} onClick={()=>setOpen(v=>!v)}>{open?'推薦理由を閉じる':'推薦理由を見る'}</button>{open&&<p id={id}>{text}</p>}</div>;
}

export function opinionNumber(id:string|number|undefined,candidates:Candidate){
  if(id==='none')return '該当する意見がない';
  if(!/^(?:[1-9]|10)$/.test(String(id)))return '番号未保存';
  return `意見番号 ${id}`+(usesAxis(candidates)?Number(id)<=7?'（主軸）':'（別視点）':'（独立した意見）');
}
export function OpinionNumber({id,candidates}:{id:string|number|undefined;candidates:Candidate}){
  return <strong className="news-opinion-number">{opinionNumber(id,candidates)}</strong>;
}
