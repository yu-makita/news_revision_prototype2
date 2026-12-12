import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/interaction_latency');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});const page=await browser.newPage({viewport:{width:390,height:900},serviceWorkers:'block'});page.setDefaultTimeout(20000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));const check=(name,value)=>{if(!value)throw Error(name);checks.push(name)};
const get=async p=>(await page.request.get(base+'/api'+p)).json();const turn=n=>page.locator(`.turn[data-turn-index="${n}"]`);const update=()=>page.locator('.message-update[data-message-turn="3"]').getByRole('button',{name:'ここからの会話の更新',exact:true});
let feedbackRelease,failedRelease,versionRelease;let feedbackGate=new Promise(r=>feedbackRelease=r),failedGate=new Promise(r=>failedRelease=r),versionGate=new Promise(r=>versionRelease=r);let failNext=false,holdFirst=true,holdVersion=true,feedbackPosts=0,versionPosts=0,detailGets=0;
try{
 if(!(await get('/config')).demo)throw Error('Synthetic demo required');
 await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.locator('.dialogue-card').first().click();await page.locator('.bubble').nth(5).waitFor();
 const root=(await get('/today')).conversations[0].id;
 page.on('request',r=>{if(r.method()==='GET'&&r.url()===base+'/api/conversations/'+root)detailGets++});
 await page.route('**/api/conversations/*/feedback',async route=>{const b=route.request().postDataJSON();feedbackPosts++;if(b.kind==='affirmation'&&holdFirst){holdFirst=false;await feedbackGate}if(b.kind==='affirmation'&&failNext){failNext=false;await failedGate;return route.fulfill({status:503,json:{detail:'合成の保存失敗'}})}return route.continue()});
 const started=Date.now();await turn(1).getByRole('button',{name:'私っぽい',exact:true}).click();await turn(1).getByText('私っぽい · 保存中',{exact:true}).waitFor();const displayMs=Date.now()-started;
 check('approval appears before server acknowledgment',true);check('in-flight approval is disabled',await turn(1).getByRole('button',{name:'私っぽい',exact:true}).isDisabled());
 await turn(3).getByRole('button',{name:'私っぽい',exact:true}).click();await turn(3).getByText('私っぽい · 保存中',{exact:true}).waitFor();check('second approval renders instantly while first request waits',true);
 check('learning disabled until save acknowledgments',await page.getByRole('button',{name:/^AIに学習させる/}).isDisabled());check('approval stage has no analysis',(await get('/values/history')).length===0);
 feedbackRelease();await turn(1).getByText('私っぽい · 学習未確定',{exact:true}).waitFor();await turn(3).getByText('私っぽい · 学習未確定',{exact:true}).waitFor();check('two approvals saved without full detail reload',detailGets===0&&(await get('/conversations/'+root)).feedback.length===2);
 failNext=true;await turn(5).getByRole('button',{name:'私っぽい',exact:true}).click();await turn(5).getByText('私っぽい · 保存中',{exact:true}).waitFor();failedRelease();await page.getByRole('alert').waitFor();await page.waitForFunction(()=>!document.querySelector('.turn[data-turn-index="5"]').textContent.includes('保存中'));
 check('failed save rolls back only failed approval',await turn(5).getByRole('button',{name:'私っぽい',exact:true}).isEnabled()&&(await get('/conversations/'+root)).feedback.length===2);
 await turn(3).getByRole('button',{name:/発言を訂正|もう一度訂正/}).click();await page.getByLabel('あなたの言葉で',{exact:true}).fill('引き受ける前に、具体的な条件を確認したい。');await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});await update().waitFor();
 check('new button wording and no extra correction GET',await update().isEnabled()&&detailGets===0);
 const before=await get('/conversations/'+root),correction=before.feedback.find(e=>e.kind==='correction'&&e.state==='draft');
 await page.route('**/api/conversations/*/versions',async route=>{versionPosts++;if(holdVersion){holdVersion=false;await versionGate}return route.continue()});
 await update().click();check('revision disabled immediately',await update().isDisabled());check('revision is grey while pending',await update().evaluate(e=>getComputedStyle(e).backgroundColor==='rgb(146, 153, 163)'));
 await update().evaluate(e=>e.click());check('double click cannot issue another request',versionPosts===1);versionRelease();await page.waitForFunction(()=>document.querySelector('.message-update[data-message-turn="3"]').textContent.includes('実行済み'));
 check('revision stays disabled after completion',await update().isDisabled());check('success consumes compact version response without GET',detailGets===0);const revised=await get('/conversations/'+root);check('server tracks exact correction ID',revised.revision_uses[correction.id].status==='done');
 await page.reload();await page.locator('.dialogue-card').first().click();await update().waitFor();check('disabled revision restores after reload',await update().isDisabled());
 for(const width of [390,1280]){await page.setViewportSize({width,height:900});await update().scrollIntoViewIfNeeded();check('no horizontal overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.screenshot({path:path.join(out,'used-'+width+'.png')})}
 const counts=versionPosts;await update().evaluate(e=>e.click());check('used correction cannot issue another request',versionPosts===counts);
 await page.getByRole('button',{name:'続きの会話を見る（3往復）',exact:true}).click();await page.locator('.bubble').nth(11).waitFor();check('extension keeps correction consumed',await update().isDisabled());
 await turn(3).getByRole('button',{name:/発言を訂正|もう一度訂正/}).click();await page.getByLabel('あなたの言葉で',{exact:true}).fill('別の訂正として、相手が困っている理由も確認してから決めたい。');await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});await page.waitForFunction(()=>!document.querySelector('.message-update[data-message-turn="3"] button').disabled);check('new correction enables a fresh revision',await update().isEnabled());check('draft and generation never start learning',(await get('/values/history')).length===0);check('no runtime errors',errors.length===0);
 await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,approval_display_ms:displayMs,synthetic_only:true},null,2));console.log(JSON.stringify({passed:checks.length,checks,approval_display_ms:displayMs}));
}catch(e){feedbackRelease?.();failedRelease?.();versionRelease?.();await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});throw e}finally{await browser.close()}
