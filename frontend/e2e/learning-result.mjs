import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';
if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/learning_result');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const page=await browser.newPage({viewport:{width:390,height:844},serviceWorkers:'block'});page.setDefaultTimeout(20000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));
const check=(name,v)=>{if(!v)throw Error(name);checks.push(name)};
const get=async p=>(await page.request.get(base+'/api'+p)).json();
async function open(){await page.locator('.dialogue-card').first().click();await page.locator('.bubble').nth(5).waitFor()}
try{
if(!(await get('/config')).demo)throw Error('Synthetic demo required');
await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await open();
const root=(await get('/today')).conversations[0].id;
await page.locator('.turn[data-turn-index="1"]').getByRole('button',{name:'私っぽい',exact:true}).click();
await page.locator('.turn[data-turn-index="3"]').getByRole('button',{name:'発言を訂正',exact:true}).click();
await page.getByLabel('あなたの言葉で',{exact:true}).fill('机は二人一組で運び、値札の枚数を先に確認したい。');
await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});
await page.getByRole('button',{name:/^AIに学習させる/}).click();await page.waitForFunction(()=>document.querySelector('.learning-result')?.textContent.includes('価値観分析が完了'));
const saved=await get('/conversations/'+root),r=saved.learning_result;
check('confirmed correction and approval counted from saved events',r.counts.total===2&&r.counts.corrections===1&&r.counts.affirmations===1);
check('saved pair summary available directly',r.update_state==='saved'&&await page.locator('.learning-result > table').count()>0);
check('saved judgment criteria shown',r.learned_points.length>0&&(await page.locator('.learning-result').textContent()).includes(r.learned_points[0]));
await page.reload();await open();await page.locator('.learning-result').waitFor();
check('reload restores identical persisted result',JSON.stringify((await get('/conversations/'+root)).learning_result)===JSON.stringify(r));
await page.locator('.learning-result-evidence > summary').click();
check('evidence and per-utterance saved value records are inspectable',await page.getByText('この発言による価値観の更新記録',{exact:true}).count()===2);
await page.locator('.learning-result-evidence > summary').click();
await page.locator('.learning-result').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'saved-mobile.png')});
const profile=(score,learning)=>({value:'権力',score,learning,learning_version:'evidence-coverage-2'});
const row=(value,score,learning)=>({value,before:profile(65,32),after:profile(65+score,32+learning),score_delta:score,learning_delta:learning,learning_comparable:true,changed:!!(score||learning),complete_chain:true,note:'',event_updates:[]});
let fixture={...saved,learning_result:{...r,values:[row('権力',-6,6),row('自主性',5,5),row('安全',0,0)]}};
await page.route('**/api/conversations/'+root,async route=>route.request().method()==='GET'?route.fulfill({json:fixture}):route.continue());
await page.reload();await open();
const section=page.getByRole('region',{name:'今回の学習結果'});
await section.getByText('65 → 59',{exact:true}).waitFor();
check('score decrease and learning increase displayed separately',(await section.textContent()).includes('−6')&&(await section.textContent()).includes('+6pt'));
check('score increase visible',await section.getByText('65 → 70',{exact:true}).isVisible());
check('unchanged values folded initially',!await section.getByRole('rowheader',{name:'安全',exact:true}).isVisible());
await section.locator('summary').filter({hasText:'変化のなかった価値観'}).click();check('unchanged values can be inspected',await section.getByRole('rowheader',{name:'安全',exact:true}).isVisible());
for(const width of [320,390,1280]){
 await page.setViewportSize({width,height:900});await section.scrollIntoViewIfNeeded();
 check('no horizontal overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 const size=await page.locator('.bubble-actions .correct-button').first().evaluate(e=>({font:getComputedStyle(e).fontSize,height:e.getBoundingClientRect().height}));
 check('small chat actions preserved '+width,size.font==='10px'&&size.height<=20);
 check('bottom navigation clears result content '+width,await page.evaluate(()=>{const s=document.querySelector('.learning-result'),n=document.querySelector('.bottom-nav');window.scrollTo(0,document.body.scrollHeight);return !n||s.getBoundingClientRect().bottom<=n.getBoundingClientRect().top+1}));
 await section.scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'comparison-'+width+'.png')});
}
fixture={...saved,learning_result:{...r,values:[],learned_points:[],analysis_state:'failed',update_state:'not_recorded',rag_state:'blocked'}};
await page.reload();await open();await section.getByText('価値観分析に失敗した発言があります。保存済みの評価は保持されています。',{exact:true}).waitFor();
check('failure never fabricates score comparison',await section.locator('table').count()===0&&(await section.textContent()).includes('価値観更新の保存記録はありません'));
fixture.learning_result={...fixture.learning_result,analysis_state:'processing',update_state:'waiting',rag_state:'processing'};
await page.reload();await open();await section.getByText('価値観分析は未完了です。以下は保存を確認できた分の結果です。',{exact:true}).waitFor();check('unfinished analysis explicit',true);
fixture={...saved,learning_result:{...r,values:[{...row('権力',0,0),before:null,score_delta:null,learning_delta:null,learning_comparable:false}]}};
await page.reload();await open();await section.getByText('前値なし → 65',{exact:true}).waitFor();check('missing previous value is not invented',(await section.textContent()).includes('比較できません'));
check('no runtime errors',errors.length===0);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}catch(e){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});throw e}finally{await browser.close()}
