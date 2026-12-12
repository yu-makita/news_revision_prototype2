import {it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import ValueAnalysisReport from './ValueAnalysisReport';
import type {ValueReport,Profile} from './api';
const p=(score:number,learning:number)=>({value:'自主性',score,learning,learning_version:'evidence-coverage-2'}) as Profile;
const report:ValueReport={kind:'correction',original_ai_text:'お店は一緒に探しましょう。',user_text:'お店を探してくれると助かります！',reason:'役割を分けたい。',comparison:{kind:'judgment',unchanged:['協力して旅行を準備する'],added:[],removed:[],changed:['一緒に探すから相手に依頼へ'],explanation:'協力自体は元からある。'},assessment:{relevance:70,importance:40,uncertainty:40,interpretation:'役割を分けたい可能性',report:{quote:'探してくれると助かります！',value_reason:'依頼する表現',delta_support:'役割の明確化',past_consistency:'不明',alternatives:['単に負担を減らしたい可能性'],strength:'weak'}},prior_profiles:[],prior_confirmed_evidence:[],calculation:null,config:null,novelty:null,before_factors:{q:10,d:20,c:10},after_factors:{q:20,d:20,c:20},note:'旧記録の計算入力なし'};
it('separates unchanged cooperation from new division of roles and shows weak evidence',()=>{
 const html=renderToStaticMarkup(<ValueAnalysisReport report={report} value="自主性" before={p(65,20)} after={p(66,25)}/>);
 for(const text of ['一緒に探しましょう','探してくれると助かります','協力して旅行','相手に依頼','根拠の強さ','弱い','後付けで推測しません','0.4Q'])expect(html).toContain(text);
 expect(html).not.toContain('分子=');
});
it('approval is represented as approval rather than correction',()=>{
 const html=renderToStaticMarkup(<ValueAnalysisReport report={{...report,kind:'affirmation',comparison:{...report.comparison!,kind:'affirmation'}}} value="自主性" before={p(65,20)} after={p(65,20)}/>);
 expect(html).toContain('本人が承認した発言');expect(html).not.toContain('<strong>元のAI発言</strong>');expect(html).toContain('変化なし');
});
it('old or missing reports never get fabricated explanations',()=>{expect(renderToStaticMarkup(<ValueAnalysisReport value="権力" before={null} after={null}/>)).toContain('保存されていません')});
