import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import LearningHistory,{LearningChange} from './LearningHistory';
import type {LearningEvent,Profile} from './api';
const p=(learning:number,version?:string):Profile=>({value:'同調',score:50,learning,learning_version:version,interpretation:'条件を確認する',unknowns:[],conditions:[],evidence_ids:[]});
describe('stored learning history',()=>{
  it('shows no imaginary history and breaks comparisons at formula transitions',()=>{
    expect(renderToStaticMarkup(<LearningHistory events={[]} value="同調"/>)).toContain('保存済み履歴はありません');
    const html=renderToStaticMarkup(<LearningChange before={p(26.78)} after={p(20,'evidence-coverage-2')}/>);
    expect(html).toContain('算式変更・増減比較なし');expect(html).not.toContain('-6.78');
  });
  it('uses exact persisted values and links events to the approved original text',()=>{
    const event:LearningEvent={source_id:'private-key',value:'同調',before:p(20,'evidence-coverage-2'),after:p(25,'evidence-coverage-2'),created_at:'2026-12-10T00:00:00Z',evidence:{confirmation_id:'batch',kind:'affirmation',text:'その場の条件を確かめてから返事する。'},active:true};
    const html=renderToStaticMarkup(<LearningHistory events={[event]} value="同調"/>);
    expect(html).toContain('時系列グラフ');expect(html).toContain('私っぽい');expect(html).toContain('その場の条件を確かめてから返事する。');expect(html).toContain('+5.00');expect(html).not.toContain('private-key');
  });
  it('draws saved nonzero learning at the actual height, and distinguishes absent values',()=>{
    const event:LearningEvent={source_id:'test',value:'同調',before:p(65,'evidence-coverage-2'),after:p(68.75,'evidence-coverage-2'),created_at:'2026-12-10 07:54:27.218015+00',evidence:{confirmation_id:'batch',kind:'correction',text:'保存された本人の訂正'},active:true};
    let html=renderToStaticMarkup(<LearningHistory events={[event]} value="同調" current={event.after}/>);
    expect(html).toContain('data-learning="68.75"');expect(html).toContain('cy="64.375"');expect(html).toContain('学習イベント一覧');expect(html).not.toContain('data-learning="0"');
    html=renderToStaticMarkup(<LearningHistory events={[{...event,after:{...event.after,learning:null as unknown as number}}]} value="同調"/>);
    expect(html).toContain('データなし');expect(html).not.toContain('<circle');expect(html).not.toContain('null%');
  });
});
