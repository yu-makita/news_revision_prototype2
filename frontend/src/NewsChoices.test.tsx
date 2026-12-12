import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import NewsChoices,{usesAxis,RATINGS,REASONS,type Candidate} from './NewsChoices';
const independent:Candidate={main_issue:'どの条件を重視しますか？',gradient_opinions:Array.from({length:7},(_,i)=>`意見の原文 ${i+1}`),alternative_perspectives:Array.from({length:3},(_,i)=>({perspective:`観点 ${i+8}`,opinion:`意見の原文 ${i+8}`})),is_fallback:true};
const axis:Candidate={...independent,generation_version:'axis_v2',is_fallback:false,left_label:'費用を重視',right_label:'利便性を重視',axis_positions:[1,2,3,4,5,6,7],opinion_ids:Array.from({length:10},(_,i)=>String(i+1)),self_check:{natural_axis:true,ordered:true,distinct:true}};
describe('Streamlit-compatible news selection',()=>{
  it('keeps independent and old candidates off the ordered slider',()=>{
    expect(usesAxis(independent)).toBe(false);expect(usesAxis({...axis,generation_version:undefined})).toBe(false);expect(usesAxis({...axis,self_check:{ordered:false}})).toBe(false);expect(usesAxis({...axis,gradient_opinions:Array(7).fill('重複')})).toBe(false);
  });
  it('shows valid axis 1..7 starting at 4 without selecting it',()=>{
    expect(usesAxis(axis)).toBe(true);const html=renderToStaticMarkup(<NewsChoices candidates={axis} selected="" onSelect={()=>{}} disabled={false}/>);
    expect(html).toContain('type="range"');expect(html).toContain('min="1"');expect(html).toContain('max="7"');expect(html).toContain('value="4"');expect(html).toContain('まだ意見を選んでいません');expect(html).toContain('別の視点から選ぶ（8〜10）');
  });
  it('keeps nine independent cards, tenth separately, and none outside the grid',()=>{
    const html=renderToStaticMarkup(<NewsChoices candidates={independent} selected="10" onSelect={()=>{}} disabled={false}/>);
    expect(html.match(/class="news-choice"/g)).toHaveLength(10);expect(html).toContain('aria-label="意見1から9"');expect(html).toContain('class="news-tenth"');expect(html).toContain('✓ 意見 10 を選択中');expect(html).not.toContain('type="range"');expect(html).not.toContain('type="radio"');
  });
  it('does not rewrite candidate data and preserves selected ID when slider starts elsewhere',()=>{
    const before=JSON.stringify(axis);const html=renderToStaticMarkup(<NewsChoices candidates={axis} selected="7" onSelect={()=>{}} disabled/>);
    expect(JSON.stringify(axis)).toBe(before);expect(html).toContain('位置を変えただけでは選択は変わりません');expect(html).toContain('意見の原文 7');expect(html).toContain('disabled');
  });
  it('keeps exact existing rating and reason values rather than inventing a numeric scale',()=>{
    expect(RATINGS).toEqual(['合っている','一部合っている','違う','判断できない']);expect(REASONS).toEqual(['特にない・わからない','重視することが違う','状況によって判断が変わる','私の考えを誤解している','その他']);
  });
});
