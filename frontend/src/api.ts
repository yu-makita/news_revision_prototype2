import {savedTime} from './time';
export type Session={user_id:string|null;admin:boolean;csrf:string};
export type Config={login_mode:'participant_id'|'code';demo:boolean;schedule_time:string;timezone:string;daily_count:number;capabilities?:string[]};
export type Message={turn_index:number;speaker:'avatar'|'opponent';text:string;referenced_memory_ids:string[];id?:string};
export type Card={score_changes?:{value:string;before:number;after:number;source_id:string}[];engaged?:boolean;daily_assigned?:boolean;daily_date?:string|null;id:string;title:string;mode:'daily'|'extra'|'growth';study_mode?:'normal'|'onishi';summary:string;opponent:{name:string;role:string;stance:string;avatar_url?:string|null};created_at:string;target_value:string|null;slot:number|null;preview:{speaker:string;text:string}[];correction_count?:number;related_values?:string[]};
export type Profile={value:string;score:number;learning:number;interpretation:string;unknowns:string[];evidence_ids:string[];conditions:string[];learning_version?:string;q?:number;d?:number;c?:number};
export type Calculation={version:string;config:{prior_weight:number;quantity_target:number;diversity_target:number;similarity:number};score:{formula:string;prior:number;prior_weight:number;numerator:number;denominator:number;raw_score:number;inputs:{source_id:string;relevance:number;importance:number;numerator:number}[];excluded_source_ids:string[]};coverage:{formula:string;q:number;d:number;c:number;quantity_contribution:number;diversity_contribution:number;specificity_contribution:number;contexts:string[];groups:{source_ids:string[];relevance:number;detail:number}[]}};
export type ValueReport={source_id?:string;kind:string;original_ai_text?:string|null;user_text?:string|null;reason?:string;comparison?:{kind:string;unchanged:string[];added:string[];removed:string[];changed:string[];explanation:string}|null;assessment?:{relevance:number;importance:number;uncertainty:number;interpretation:string;report?:{quote:string;value_reason:string;delta_support:string;past_consistency:string;alternatives:string[];strength:string}}|null;prior_profiles:{value:string;score:number;learning:number;interpretation?:string}[];prior_confirmed_evidence:{source_id:string;text:string;reason?:string}[];calculation?:Calculation|null;config?:Calculation['config']|null;novelty?:{score_included:boolean;coverage_groups:Calculation['coverage']['groups']}|null;before_factors:{q:number|null;d:number|null;c:number|null};after_factors:{q:number|null;d:number|null;c:number|null};note:string};
export type Correction={active?:boolean;id:string;turn_index:number;text:string;reason:string;created_at:string;analysis_status:string;rag_status:string;learned:string;updates:{value:string;before:Profile|null;after:Profile}[]};
export type LearningEvent={source_id:string;value:string;before:Profile|null;after:Profile;created_at:string;evidence:{kind:string;text:string;message_id?:string;state?:string;confirmation_id?:string|null;confirmed_at?:string|null};active:boolean;report?:ValueReport};
export type Feedback={id:string;message_id:string;kind:'affirmation'|'correction';text:string;reason:string;state:'draft'|'confirmed'|'superseded';analysis_status:string;rag_status:string;analysis?:{summary:string;judgment_criteria:string[]};updates?:LearningEvent[];batch_id?:string;legacy?:boolean;client_status?:'saving';learning_route?:{person_model:boolean;person_text:string;rationale:string;knowledge:unknown[]}};
export type FeedbackPatch={feedback_patch:true;version_id:string;event:Feedback;superseded_ids:string[]};
export type RevisionUse={status:'running'|'done'|'failed';version_id?:string};
export type BatchValue={value:string;before:Profile|null;after:Profile|null;score_delta:number|null;learning_delta:number|null;learning_comparable:boolean;changed:boolean;complete_chain:boolean;note:string;event_updates:{source_id?:string;created_at?:string;before:Profile|null;after:Profile|null;report?:ValueReport}[]};
export type BatchResult={batch_id:string;counts:{total:number;corrections:number;affirmations:number;analysis_completed:number;analysis_failed:number};analysis_state:string;rag_state:string;compared_events:number;update_state:string;values:BatchValue[];learned_points:string[]};
export type Conversation=Card&{messages:Message[];corrections:Correction[];version_id?:string;active_version?:string;versions?:{id:string;parent:string|null;kind:string;created_at:string}[];feedback?:Feedback[];feedback_history?:Feedback[];latest_batch?:string;learning_result?:BatchResult|null;revision_uses?:Record<string,RevisionUse>;compact_view?:boolean;study_mode?:string;knowledge?:Knowledge[]};
export type User={user_id:string;display_name:string;enabled:boolean;dialogue_mode?:'normal'|'onishi'};
export type Job={id:string;user_id:string;day:string;kind:string;status:'pending'|'running'|'done'|'failed';result:{conversation_ids?:string[];error_code?:string;failed_slot?:number;mode?:string}|null;attempts:number};
let csrfToken='';
export function setCsrf(token:string){csrfToken=token}
export class ApiError extends Error{constructor(public status:number,message:string){super(message)}}
export async function api<T>(path:string,method='GET',body?:unknown,signal?:AbortSignal):Promise<T>{
  const response=await fetch('/api'+path,{method,credentials:'same-origin',cache:'no-store',signal,
    headers:{...(body!==undefined?{'Content-Type':'application/json'}:{}),...(method!=='GET'?{'X-CSRF-Token':csrfToken}:{})},
    body:body===undefined?undefined:JSON.stringify(body)});
  const data=await response.json();
  if(!response.ok)throw new ApiError(response.status,typeof data.detail==='string'?data.detail:'処理に失敗しました。');
  return data as T;
}
export const VALUES=['自主性','刺激','快楽','達成','権力','安全','同調','伝統','博愛','普遍主義'];
export function jstDate(value=new Date()){return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Tokyo'}).format(value)}
export function displayDate(value:string){return new Intl.DateTimeFormat('ja-JP',{timeZone:'Asia/Tokyo',month:'short',day:'numeric'}).format(savedTime(value)??new Date(NaN))}

export type Knowledge={knowledge_id:string;root_id:string;feedback_id:string;message_id:string;version_id:string;source_id:string;company_id:string;content:string;claim_type:'unspecified'|'experience'|'hypothesis'|'measured'|'verified';status:'proposed'|'confirmed'|'rejected';original_text:string;original_reason:string;context_text:string;active:boolean;confirmed_at:string|null;proposal:{content:string;evidence_quote:string;original_ai_text:string;details:Record<string,string|null>}};
