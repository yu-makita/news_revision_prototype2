import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {LearningResult,type Learning} from './NewsSaved';
import {SavedRows} from './NewsMode';
describe('news completion and history',()=>{
  it('distinguishes pending, completed, failed and unknown without inventing scores',()=>{
    for(const [status,message] of [['pending','処理中'],['completed','完了しました'],['failed','失敗しています'],['unknown','確認できません']]){
      const result:Learning={status,rag_status:'unknown',individual_values:[],score_changes:[],score_note:'Schwartzスコアは直接更新しません。'};
      const html=renderToStaticMarkup(<LearningResult result={result}/>);expect(html).toContain(message);expect(html).not.toContain('+3');expect(html).toContain('直接更新しません');
    }
  });
  it('shows persisted before, after and delta without inventing other values',()=>{
    const html=renderToStaticMarkup(<LearningResult result={{status:'completed',rag_status:'succeeded',individual_values:[],score_changes:[{value:'自主性',before:62,after:65,delta:3}],score_note:'保存済み履歴'}}/>);
    expect(html).toContain('62 → 65（+3）');expect(html).not.toContain('安全：');
  });
  it('renders confirmed evidence verbatim and hides internal fields',()=>{
    const html=renderToStaticMarkup(<SavedRows title="本人の回答" rows={[{session_id:'SECRET_SESSION',user_id:'SECRET_USER',news_id:'SECRET_NEWS',correction_id:'SECRET_UUID',prediction_matched:'TRUE',title:'図書館の開館時間',user_final_opinion:'平日の利用者も考えてほしい。',evaluations:[{hypothesis:'公平さを重視',rating:'一部合っている',text:'利用条件も見たい'}]}]}/>);
    expect(html).toContain('図書館の開館時間');expect(html).toContain('平日の利用者も考えてほしい。');expect(html).toContain('利用条件も見たい');expect(html).not.toContain('SECRET');expect(html).not.toContain('TRUE');expect(html).not.toContain('correction_id');
  });
});
