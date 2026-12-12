import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import LearningResult from './LearningResult';
import type {BatchResult,BatchValue,Profile} from './api';
const p=(score:number,learning:number):Profile=>({value:'権力',score,learning,learning_version:'evidence-coverage-2',interpretation:'',unknowns:[],conditions:[],evidence_ids:[]});
const row=(value:string,score:number,learning:number):BatchValue=>({value,before:p(65,32),after:p(65+score,32+learning),score_delta:score,learning_delta:learning,learning_comparable:true,changed:!!(score||learning),complete_chain:true,note:'',event_updates:[]});
const result=(values:BatchValue[]):BatchResult=>({batch_id:'saved',counts:{total:2,corrections:1,affirmations:1,analysis_completed:2,analysis_failed:0},analysis_state:'completed',rag_state:'completed',compared_events:2,update_state:'saved',values,learned_points:['二人で運ぶ前にペアを決めたい。']});
const render=(r:BatchResult)=>renderToStaticMarkup(<LearningResult result={r} events={[]}/>);
describe('persisted batch learning results',()=>{
  it('shows score increases/decreases and learning percentage points directly, unchanged folded',()=>{
    const html=render(result([row('権力',-6,6),row('自主性',5,5),row('安全',0,0)]));
    expect(html).toContain('65 → 59');expect(html).toContain('−6');expect(html).toContain('+5');expect(html).toContain('32% → 38%');expect(html).toContain('+6pt');expect(html).toContain('変化なし');
    expect(html.indexOf('権力')).toBeLessThan(html.indexOf('<details>'));expect(html.indexOf('安全')).toBeGreaterThan(html.indexOf('変化のなかった価値観'));expect(html).toContain('訂正 1件・肯定 1件');
  });
  it('does not invent missing previous values or compare different formulas',()=>{
    const v=row('権力',0,0);v.before=null;v.score_delta=null;v.learning_delta=null;v.learning_comparable=false;
    let html=render(result([v]));expect(html).toContain('前値なし');expect(html).toContain('比較できません');expect(html).not.toContain('+65');
    v.before=p(65,32);html=render(result([v]));expect(html).toContain('算式変更・増減比較なし');
  });
  it('separates analysis failure/processing, missing DB updates and RAG completion',()=>{
    const r=result([]);r.analysis_state='failed';r.update_state='not_recorded';r.learned_points=[];
    let html=render(r);expect(html).toContain('価値観分析に失敗');expect(html).toContain('価値観更新の保存記録はありません');expect(html).toContain('RAGへの記憶保存：反映済み');expect(html).not.toContain('<table');
    r.analysis_state='processing';r.update_state='waiting';html=render(r);expect(html).toContain('価値観分析は未完了');expect(html).toContain('保存記録はまだありません');
  });
  it('renders only saved criteria safely and reproduces the same result on reload',()=>{
    const r=result([row('権力',-6,6)]);r.learned_points=['<script>保存済みの原文</script>'];const html=render(r);
    expect(html).toContain('&lt;script&gt;保存済みの原文');expect(html).not.toContain('<script>');expect(render(JSON.parse(JSON.stringify(r)))).toBe(html);
  });
});
