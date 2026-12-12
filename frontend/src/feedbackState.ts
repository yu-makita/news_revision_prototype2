import type {Conversation,Feedback,FeedbackPatch} from './api';
export function activeCorrection(c:Conversation,messageId:string){const events=(c.feedback||[]).filter(e=>e.message_id===messageId&&e.kind==='correction');return events.filter(e=>e.state==='draft').at(-1)||events.filter(e=>e.state==='confirmed').at(-1)}
export function applyFeedbackPatch(c:Conversation,p:FeedbackPatch,replaceId?:string):Conversation{
 if(c.version_id!==p.version_id)return c;
 const removed=new Set([...p.superseded_ids,...(replaceId&&replaceId!==p.event.id?[replaceId]:[])]);
 const existing=(c.feedback_history||c.feedback||[]).find(e=>e.id===p.event.id);
 const event={...existing,...p.event,client_status:p.event.client_status};
 const merge=(rows:Feedback[])=>[...rows.filter(e=>e.id!==event.id&&!removed.has(e.id)),event];
 const history=(c.feedback_history||c.feedback||[]).filter(e=>e.id!==event.id&&e.id!==replaceId).map(e=>removed.has(e.id)?{...e,state:'superseded' as const}:e);
 return {...c,feedback:merge(c.feedback||[]).filter(e=>e.state!=='superseded'),feedback_history:[...history,event]};
}
export function optimisticFeedback(c:Conversation,event:Feedback){return applyFeedbackPatch(c,{feedback_patch:true,version_id:c.version_id!,event,superseded_ids:(c.feedback||[]).filter(e=>e.message_id===event.message_id&&e.state==='draft').map(e=>e.id)})}
export function rollbackFeedback(c:Conversation,before:Conversation,event:Feedback){
 if(c.id!==before.id||c.version_id!==before.version_id||!(c.feedback||[]).some(e=>e.id===event.id))return c;
 const affected=(rows:Feedback[])=>rows.filter(e=>e.message_id===event.message_id&&e.state==='draft');
 const old=affected(before.feedback||[]),ids=new Set(old.map(e=>e.id));
 return {...c,feedback:[...(c.feedback||[]).filter(e=>e.id!==event.id&&!ids.has(e.id)),...old],feedback_history:[...(c.feedback_history||[]).filter(e=>e.id!==event.id&&!ids.has(e.id)),...(before.feedback_history||before.feedback||[]).filter(e=>ids.has(e.id))]};
}
export function mergeWorkspaceView(c:Conversation,v:Partial<Conversation>):Conversation{
 const old=new Map([...(c.feedback_history||[]),...(c.feedback||[])].map(e=>[e.id,e]));
 const enrich=(rows:Feedback[])=>rows.map(e=>({...old.get(e.id),...e}));
 return {...c,...v,...(v.feedback?{feedback:enrich(v.feedback)}:{}),...(v.feedback_history?{feedback_history:enrich(v.feedback_history)}:{})};
}
