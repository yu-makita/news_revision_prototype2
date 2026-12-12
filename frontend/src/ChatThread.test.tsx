import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import ChatThread,{avatarSource,orderedCorrections} from './ChatThread';
import type {Conversation,Correction} from './api';

const correction=(id:string,text:string,created_at:string):Correction=>({id,text,created_at,turn_index:1,reason:'家族の時間を優先したい',analysis_status:'done',rag_status:'done',learned:'安全の条件を学びました',updates:[]});
const conversation:Conversation={id:'conversation',title:'予定の相談',mode:'daily',summary:'休日について',opponent:{name:'相手AI',role:'友人',stance:'新しい体験'},created_at:'2026-12-10',target_value:null,slot:0,preview:[],messages:[{turn_index:0,speaker:'opponent',text:'出かけてみよう',referenced_memory_ids:[]},{turn_index:1,speaker:'avatar',text:'元の発言',referenced_memory_ids:[]}],corrections:[]};
const render=(c=conversation)=>renderToStaticMarkup(<ChatThread conversation={c} onEdit={()=>{}}/>);

describe('chat presentation without storage mutations',()=>{
  it('keeps uncorrected messages and shows only opponent icon',()=>{
    const html=render();expect(html).toContain('元の発言');expect(html).not.toContain('<del');expect(html).not.toContain('訂正済み');expect(html.match(/class="chat-avatar"/g)).toHaveLength(1);expect(html).toContain('/avatar-default.svg');
  });
  it('presents latest correction with original and keeps all evidence records',()=>{
    const c={...conversation,corrections:[correction('new','最新の訂正文','2026-12-10T02:00:00Z'),correction('old','最初の訂正文','2026-12-10T01:00:00Z')]};
    const before=JSON.stringify(c);const html=render(c);
    expect(html).toContain('<del class="original-text"');expect(html).toContain('訂正済み');expect(html).toContain('<p class="corrected-text" data-correction-id="new">最新の訂正文</p>');expect(html).toContain('data-correction-id="old"');expect(html).toContain('家族の時間を優先したい');expect(html).toContain('安全の条件を学びました');expect(html).toContain('記憶への反映：反映済み');expect(JSON.stringify(c)).toBe(before);
    expect(render(JSON.parse(before))).toBe(html);
  });
  it('does not apply unrelated turn corrections',()=>{
    expect(render({...conversation,corrections:[{...correction('other','別の発言',''),turn_index:3}]})).not.toContain('訂正済み');
  });
  it('keeps stable order when timestamps are equal and missing',()=>{
    const entries=[correction('first','first',''),correction('last','last','')];expect(orderedCorrections(entries,1).at(-1)?.id).toBe('last');expect(entries[0].id).toBe('first');
  });
  it('supports configured same-origin image and rejects unsafe image URLs',()=>{
    expect(avatarSource('/icon.svg')).toBe('/icon.svg');expect(render({...conversation,opponent:{...conversation.opponent,avatar_url:'/icon.svg'}})).toContain('src="/icon.svg"');
    for(const url of ['javascript:alert(1)','data:image/svg+xml,unsafe','//external.example/icon.png','https://external.example/icon.png'])expect(avatarSource(url)).toBe('/avatar-default.svg');
  });
  it('marks consecutive messages and omits repeated speaker label',()=>{
    const html=render({...conversation,messages:[conversation.messages[0],{...conversation.messages[0],turn_index:2}]});expect(html).toContain('opponent consecutive');expect(html.match(/class="speaker"/g)).toHaveLength(1);
  });
  it('renders long user text as text and preserves it',()=>{
    const text='<script>alert(1)</script>'+('長文'.repeat(1000));const html=render({...conversation,corrections:[correction('long',text,'')]});expect(html).not.toContain('<script>');expect(html).toContain('&lt;script&gt;');expect(html).toContain('長文'.repeat(1000));
  });
  it('disables a used correction and re-enables a newly saved correction',()=>{
    const feedback={id:'old-correction',message_id:'m',kind:'correction' as const,text:'本人の訂正',reason:'',state:'draft' as const,analysis_status:'not_confirmed',rag_status:'not_confirmed'};
    const c={...conversation,messages:[conversation.messages[0],{...conversation.messages[1],id:'m'}],feedback:[feedback],revision_uses:{'old-correction':{status:'done' as const}}};
    let html=renderToStaticMarkup(<ChatThread conversation={c} onEdit={()=>{}} onRevise={()=>{}}/>);
    expect(html).toContain('ここからの会話の更新');expect(html).toContain('class="primary full" disabled=""');expect(html).toContain('実行済み');
    html=renderToStaticMarkup(<ChatThread conversation={{...c,feedback:[{...feedback,id:'new-correction'}]}} onEdit={()=>{}} onRevise={()=>{}}/>);
    expect(html).not.toContain('class="primary full" disabled=""');
  });
});
