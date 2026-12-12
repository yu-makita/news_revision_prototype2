import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local demo only');
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});const page=await browser.newPage({viewport:{width:390,height:844},serviceWorkers:'block'});page.setDefaultTimeout(25000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));const check=(name,ok)=>{if(!ok)throw Error(name);checks.push(name)};
const get=async url=>(await page.request.get(base+'/api'+url)).json();
async function post(url,body,method='POST'){const session=await get('/session');const r=await page.request.fetch(base+'/api'+url,{method,data:body,headers:{Origin:base,'X-CSRF-Token':session.csrf}});if(!r.ok())throw Error(url+' '+r.status()+' '+await r.text());return r.json()}
async function adminLogin(){await page.getByRole('button',{name:'管理者ログイン',exact:true}).click();await page.getByLabel('管理者パスワード',{exact:true}).fill('local-demo-admin');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.getByRole('heading',{name:'管理コンソール',exact:true}).waitFor()}
async function userLogin(){if(await page.getByRole('button',{name:'通常ログインに戻る',exact:true}).count())await page.getByRole('button',{name:'通常ログインに戻る',exact:true}).click();await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.getByRole('heading',{name:'今日のあなたの分身は？'}).waitFor()}
async function knowledge(){await page.getByRole('button',{name:'業務ノウハウ',exact:true}).click();await page.getByRole('heading',{name:'大西コルクの業務ノウハウ'}).waitFor()}
const nav=async name=>page.getByRole('navigation',{name:'メインナビゲーション'}).getByRole('button',{name,exact:true}).click();
const out=path.resolve('../.local_transfer/admin_tacit_ui');await fs.mkdir(out,{recursive:true});
try{
 if(!(await get('/config')).demo)throw Error('Synthetic demo required');await page.goto(base);await adminLogin();
 await post('/admin/targets',{user_ids:['P9001'],target_modes:{P9001:'onishi'}},'PUT');let job=await post('/admin/generations',{user_id:'P9001',day:'2026-12-23',kind:'extra',request_id:crypto.randomUUID()});
 for(let i=0;i<30&&job.status!=='done';i++){await page.waitForTimeout(100);job=await get('/admin/generations/'+job.id)}
 check('existing generation job creates three company dialogues',job.status==='done'&&job.result.conversation_ids.length===3);const root=job.result.conversation_ids[0];
 await page.getByRole('button',{name:'ログアウト',exact:true}).click();await userLogin();
 check('ordinary users have no administrator knowledge tab',await page.getByRole('button',{name:'業務ノウハウ',exact:true}).count()===0);
 check('ordinary users cannot read admin knowledge API',(await page.request.get(base+'/api/admin/onishi')).status()===403);
 check('retired participant knowledge API is closed',(await page.request.get(base+'/api/onishi/knowledge')).status()===403);
 await nav('履歴');const history=await get('/history');const title=history.find(c=>c.id===root).title;await page.locator('.history-card').filter({hasText:title}).first().click();await page.locator('.bubble').nth(5).waitFor();
 await page.locator('.turn[data-turn-index="1"]').getByRole('button',{name:'発言を訂正',exact:true}).click();await page.getByLabel('あなたの言葉で',{exact:true}).fill('この工程では、最初に材料の状態を確認する。');await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});
 check('participant extraction and confirmation UI removed',await page.getByRole('heading',{name:'抽出された業務ノウハウ',exact:true}).count()===0&&await page.getByRole('button',{name:'確認して保存',exact:true}).count()===0);
 await page.getByRole('button',{name:'ログアウト',exact:true}).click();await adminLogin();await knowledge();await page.getByText('この工程では、最初に材料の状態を確認する。',{exact:true}).first().waitFor();
 let data=await get('/admin/onishi');check('unconfirmed correction and full context persist for administrator',data.sources.length===1&&data.sources[0].learning_state==='draft'&&!!data.sources[0].original_ai_text&&data.sources[0].root_id===root&&data.sources[0].messages.length===6);
 await page.getByRole('button',{name:'この原文をAIで整理',exact:true}).click();await page.locator('.knowledge-proposal').first().waitFor();
 check('AI draft is not confirmed knowledge', (await get('/admin/onishi')).entries.length===0);
 const edited='材料の状態を最初に確認する。確認した内容は記録に残す。';await page.getByLabel('整理したノウハウの内容',{exact:true}).first().fill(edited);await page.getByRole('button',{name:'新規登録として確定',exact:true}).first().click();await page.getByText('確定済み',{exact:true}).first().waitFor();
 data=await get('/admin/onishi');check('admin edit confirms separately from immutable AI proposal',data.entries[0].content===edited&&data.changes[0].ai.after_content!==edited&&data.changes[0].after.content===edited);
 await page.reload();await knowledge();await page.getByRole('button',{name:'整理済みノウハウ',exact:true}).click();await page.getByLabel('整理済みノウハウを検索',{exact:true}).fill('材料');await page.locator('.admin-knowledge details.panel').first().locator('summary').first().click();await page.getByText(edited,{exact:true}).first().waitFor();check('confirmed knowledge reloads and searches',true);
 await page.getByRole('button',{name:'ログアウト',exact:true}).click();await userLogin();await nav('履歴');await page.locator('.history-card').filter({hasText:title}).first().click();await page.locator('.bubble').nth(5).waitFor();const before=await get('/values');
 await page.locator('.turn[data-turn-index="3"]').getByRole('button',{name:'発言を訂正',exact:true}).click();await page.getByLabel('あなたの言葉で',{exact:true}).fill('材料ロットの記録も比較する。');await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});
 await page.locator('.turn[data-turn-index="5"]').getByRole('button',{name:'私っぽい',exact:true}).click();
 await page.getByRole('button',{name:/^AIに学習させる/}).click();await page.locator('.learning-result').getByText(/人物モデル・価値観分析は対象外/).waitFor();
 check('business-only learning leaves scores and coverage unchanged',JSON.stringify(before)===JSON.stringify(await get('/values')));
 check('learning does not invoke knowledge organization',(await page.request.get(base+'/api/onishi/knowledge')).status()===403&&await page.locator('.knowledge-panel').count()===0);
 await page.getByRole('button',{name:'ログアウト',exact:true}).click();await adminLogin();await knowledge();await page.getByRole('button',{name:'未整理分を一括選択',exact:true}).click();await page.getByRole('button',{name:'選択した2件をAIで整理',exact:true}).waitFor();await page.getByRole('button',{name:'選択した2件をAIで整理',exact:true}).click();await page.locator('.knowledge-proposal').filter({hasText:'AIの提案：追記'}).first().waitFor();
 const proposal=page.locator('.knowledge-proposal').filter({hasText:'AIの提案：追記'}).first();
 check('batch organization includes correction and affirmation', (await get('/admin/onishi')).reviews[0].sources.length===2);
 await proposal.getByRole('button',{name:'最新ノウハウと再照合',exact:true}).click();await page.getByText('既存ノウハウとの照合を更新しました。以前の案・編集履歴は保持しています。',{exact:true}).waitFor();check('recomparison preserves previous AI proposal',(await get('/admin/onishi')).reviews[0].items[0].ai_history.length===1);check('append compares the current entry with proposed content',(await proposal.innerText()).includes('既存ノウハウ')&&await proposal.getByLabel('整理したノウハウの内容',{exact:true}).inputValue()!==edited);
 await proposal.getByRole('checkbox',{name:/製品・設備・適用条件を比較/}).check();await proposal.getByRole('button',{name:'追記として確定',exact:true}).click();await proposal.getByText('確定済み',{exact:true}).waitFor();data=await get('/admin/onishi');check('append keeps previous content and source-specific audit',data.entries.length===1&&data.entries[0].revision===2&&data.changes.some(h=>h.before?.content===edited)&&data.entries[0].sources.length===2);
 const review=data.reviews.find(r=>r.items.some(p=>p.ai.action==='append'));const result=await post('/admin/onishi/organize',{source_keys:review.sources.map(s=>s.key)});check('same source reanalysis reuses the existing review',result.reused&&(await get('/admin/onishi')).changes.length===2);
 for(const width of [320,390,1280]){await page.setViewportSize({width,height:900});check('no horizontal overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.screenshot({path:path.join(out,'knowledge-'+width+'.png'),fullPage:true})}
 check('no browser exceptions',errors.length===0);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}finally{await browser.close()}
