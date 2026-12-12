import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {ArticleCard,ArticleTitle,RecommendationReason,OpinionNumber,opinionNumber} from './NewsPresentation';
import type {Candidate} from './NewsChoices';
const article={news_id:'n1',title:'元の記事タイトル',category:'地域',url:'https://example.test/original?id=1#section'};
const candidates:Candidate={main_issue:'どう選びますか？',gradient_opinions:Array.from({length:7},(_,i)=>`意見${i+1}`),alternative_perspectives:Array.from({length:3},(_,i)=>({perspective:`視点${i+8}`,opinion:`意見${i+8}`})),generation_version:'axis_v2',is_fallback:false,left_label:'左',right_label:'右',axis_positions:[1,2,3,4,5,6,7],opinion_ids:Array.from({length:10},(_,i)=>String(i+1)),self_check:{natural_axis:true,ordered:true,distinct:true}};
describe('news display using existing source fields',()=>{
  it('keeps recommended and selected flags independent',()=>{
    const html=renderToStaticMarkup(<ArticleCard article={article} recommended selected disabled={false} onPreview={()=>{}}/>);
    expect(html).toContain('data-recommended="true"');expect(html).toContain('data-selected="true"');expect(html).toContain('AIのおすすめ');expect(html).toContain('✓ 選択中');
    const plain=renderToStaticMarkup(<ArticleCard article={article} recommended={false} selected={false} disabled={false} onPreview={()=>{}}/>);expect(plain).not.toContain('AIのおすすめ');
  });
  it('places original title link outside the preview button',()=>{
    const html=renderToStaticMarkup(<ArticleCard article={article} recommended selected={false} disabled={false} onPreview={()=>{}}/>);
    expect(html).toContain('href="https://example.test/original?id=1#section"');expect(html).toContain('target="_blank"');expect(html).toContain('noreferrer noopener');expect(html.indexOf('</a>')).toBeLessThan(html.indexOf('<button'));expect(html).not.toContain('記事を読む');
  });
  it('does not invent links for absent or unsafe URL fields',()=>{
    for(const url of [undefined,'','javascript:alert(1)','data:text/html,bad']){
      const html=renderToStaticMarkup(<ArticleTitle article={{...article,url}}/>);expect(html).not.toContain('<a');expect(html).toContain(article.title);
    }
  });
  it('starts reason collapsed and omits toggle for an absent reason',()=>{
    const html=renderToStaticMarkup(<RecommendationReason text="保存済みの長い理由"/>);expect(html).toContain('aria-expanded="false"');expect(html).toContain('推薦理由を見る');expect(html).not.toContain('保存済みの長い理由');
    expect(renderToStaticMarkup(<RecommendationReason text="   "/>)).toBe('');
  });
  it('uses original opinion IDs with axis and alternative labels',()=>{
    expect(opinionNumber('5',candidates)).toBe('意見番号 5（主軸）');expect(opinionNumber(2,candidates)).toBe('意見番号 2（主軸）');
    for(const id of ['8','9','10'])expect(opinionNumber(id,candidates)).toBe(`意見番号 ${id}（別視点）`);
  });
  it('never assigns a number to none, missing IDs or malformed values',()=>{
    expect(opinionNumber('none',candidates)).toBe('該当する意見がない');for(const id of [undefined,'','0','11','05'])expect(opinionNumber(id,candidates)).toBe('番号未保存');
    const html=renderToStaticMarkup(<OpinionNumber id="none" candidates={candidates}/>);expect(html).not.toContain('意見番号');
  });
  it('does not imply ordered positions for independent saved candidates',()=>{
    expect(opinionNumber('8',{...candidates,is_fallback:true})).toBe('意見番号 8（独立した意見）');
  });
});
