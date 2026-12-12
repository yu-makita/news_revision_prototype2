import type {LearningEvent,Profile} from './api';
import {savedTime} from './time';
export function learning(p:Profile|null|undefined){const v=p?.learning;return typeof v==='number'&&Number.isFinite(v)&&v>=0&&v<=100?v:null}
export function timestamp(value:string){return savedTime(value)?.getTime()??NaN}
// Compare complete saved snapshots; do not merge over an intervening update.
function canonical(v:unknown):string{if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';if(v&&typeof v==='object')return '{'+Object.entries(v).sort(([a],[b])=>a.localeCompare(b)).map(([k,v])=>JSON.stringify(k)+':'+canonical(v)).join(',')+'}';return JSON.stringify(v)}
function chain(events:LearningEvent[]){
 if(events.length===1)return events;
 const remaining=[...events],changing=remaining.filter(e=>canonical(e.before)!==canonical(e.after));
 const roots=changing.filter(e=>!changing.some(o=>o!==e&&canonical(o.after)===canonical(e.before)));
 if(changing.length&&roots.length!==1)return null;
 let state=(roots[0]||remaining[0]).before;const result:LearningEvent[]=[];
 while(remaining.length){const candidates=remaining.filter(e=>canonical(e.before)===canonical(state));if(!candidates.length)return null;const next=candidates.find(e=>canonical(e.before)===canonical(e.after))||candidates[0];remaining.splice(remaining.indexOf(next),1);result.push(next);state=next.after}
 return result;
}
export function timeline(events:LearningEvent[],value:string){
 const grouped=new Map<string,LearningEvent[]>();
 for(const event of events){const id=event.evidence.confirmation_id?'batch:'+event.evidence.confirmation_id:'source:'+event.source_id;const group=grouped.get(id)||[];if(!group.some(e=>e.source_id===event.source_id&&e.value===event.value))group.push(event);grouped.set(id,group)}
 const groups=[...grouped].map(([id,all],index)=>({id,all,index,time:(()=>{const times=all.map(e=>timestamp(e.evidence.confirmed_at||e.created_at)).filter(Number.isFinite);return times.length?Math.min(...times):NaN})()})).sort((a,b)=>Number.isFinite(a.time)&&Number.isFinite(b.time)?a.time-b.time||a.index-b.index:Number.isFinite(a.time)?-1:Number.isFinite(b.time)?1:a.index-b.index);
 const confirmationNumbers=new Map(groups.filter(g=>g.all.some(e=>e.evidence.confirmation_id)).map((g,i)=>[g.id,i+1]));
 const rows=groups.flatMap((g,index)=>{
  const members=g.all.filter(e=>e.value===value);if(!members.length)return [];
  const ordered=chain(members),first=ordered?.[0],last=ordered?.at(-1),event=last||members[0];
  return [{id:g.id,event,members,number:confirmationNumbers.get(g.id)??0,recordNumber:index+1,confirmed:Boolean(event.evidence.confirmation_id),time:g.time,before:first?.before??null,after:last?.after??null,complete:!!ordered,learning:ordered?learning(last?.after):null,version:last?.after?.learning_version||'legacy-1'}];
 });
 const segments:typeof rows[]=[];let last:typeof rows=[];
 for(const row of rows){if(row.learning===null||!row.confirmed){last=[];continue}if(!last.length||last.at(-1)?.version!==row.version||(last.at(-1)?.number??0)+1!==row.number){last=[];segments.push(last)}last.push(row)}
 return {rows,points:rows.filter(r=>r.learning!==null&&r.confirmed),segments,total:confirmationNumbers.size};
}
