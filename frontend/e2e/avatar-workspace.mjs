import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';
if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/avatar_workspace');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const page=await browser.newPage({viewport:{width:390,height:844},serviceWorkers:'block'});page.setDefaultTimeout(20000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));
const check=(name,value)=>{if(!value)throw Error(name);checks.push(name)};
const get=async p=>(await page.request.get(base+'/api'+p)).json();
const turn=n=>page.locator(`.turn[data-turn-index="${n}"]`);
async function open(){await page.locator('.dialogue-card').first().click();await page.locator('.bubble').nth(5).waitFor()}
async function learn(){await page.getByRole('button',{name:/^AIに学習させる/}).click();await page.waitForFunction(()=>document.querySelector('.learning-panel')?.textContent.includes('反映済み'))}
async function correct(n,text){await turn(n).getByRole('button',{name:/発言を訂正|もう一度訂正/}).click();await page.getByLabel('あなたの言葉で',{exact:true}).fill(text);await page.getByLabel('理由・補足（任意）',{exact:true}).fill('本人が判断条件として確認した理由です。');await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'})}
try{
if(!(await get('/config')).demo)throw Error('Synthetic API required');
await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await open();
const today=await get('/today'),root=today.conversations[0].id,original=await get('/conversations/'+root);
check('initial daily remains six messages and three editable avatar turns',original.messages.length===6&&await page.getByRole('button',{name:/発言を訂正/}).count()===3);
check('message actions are inside each own bubble',await page.locator('.turn.avatar .bubble .bubble-actions').count()===3);
await turn(1).getByRole('button',{name:'私っぽい',exact:true}).click();await page.getByText('未確定の訂正・肯定評価：1件',{exact:true}).waitFor();
const correction='準備を引き受ける前に、誰がどこまで担当するか確認したい。';await correct(3,correction);await page.getByText('未確定の訂正・肯定評価：2件',{exact:true}).waitFor();
const boxes=await page.evaluate(()=>({message:document.querySelector('.turn[data-turn-index="3"]').getBoundingClientRect().bottom,update:document.querySelector('.message-update[data-message-turn="3"]').getBoundingClientRect().top,continuation:document.querySelector('.conversation-continue').getBoundingClientRect().top,learning:document.querySelector('.learning-panel').getBoundingClientRect().top}));check('saved notice and full-width update sit below corrected utterance',boxes.update>=boxes.message);check('continuation precedes the learning card',boxes.continuation<boxes.learning);
await page.locator('.message-update[data-message-turn="3"]').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'layout-correction-mobile.png')});await page.locator('.conversation-continue').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'layout-learning-mobile.png')});
check('drafts persist but do not enter learning history',(await get('/values/history')).length===0);
await page.reload();await open();await page.getByText('未確定の訂正・肯定評価：2件',{exact:true}).waitFor();check('drafts restore after reload',true);
await learn();await turn(3).locator('.corrected-text').filter({hasText:correction}).waitFor();
const learned=await get('/conversations/'+root),history=await get('/values/history');
check('affirmation and correction both confirmed once',learned.feedback.filter(f=>f.state==='confirmed').length===2&&history.length===20);
check('saved learning results carry actual before and after',history.every(e=>e.before&&typeof e.after.learning==='number'&&e.after.learning_version==='evidence-coverage-2'));
await turn(5).getByRole('button',{name:'私っぽい',exact:true}).click();await page.getByText('未確定の訂正・肯定評価：1件',{exact:true}).waitFor();await learn();
 await page.locator('.message-update[data-message-turn="3"]').getByRole('button',{name:'ここからの会話の更新',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('select option').length>=2);check('history protection is automatic and has no checkbox',await page.getByRole('checkbox',{name:/後続に訂正・評価がある場合/}).count()===0);
 await page.locator('.conversation-options summary').click();
const revised=await get('/conversations/'+root);check('revision preserves prefix and sealed correction',JSON.stringify(revised.messages.slice(0,4))===JSON.stringify(original.messages.slice(0,4))&&revised.feedback.some(f=>f.text===correction&&f.state==='confirmed'));
check('revision stores distinct new tail IDs',revised.messages[4].id!==original.messages[4].id&&revised.versions.length===2);
await page.getByRole('button',{name:'続きの会話を見る（3往復）',exact:true}).click();await page.locator('.bubble').nth(11).waitFor();const extended=await get('/conversations/'+root);
check('extension appends exactly six turns',extended.messages.length===12&&extended.messages.slice(6).filter(m=>m.speaker==='avatar').length===3);
check('previous revision is immutable',JSON.stringify(extended.messages.slice(0,6))===JSON.stringify(revised.messages));
await turn(11).getByRole('button',{name:'私っぽい',exact:true}).click();await page.getByText('未確定の訂正・肯定評価：1件',{exact:true}).waitFor();await learn();check('extended avatar utterances support confirmation',(await get('/conversations/'+root)).feedback.some(f=>f.message_id===extended.messages[11].id&&f.state==='confirmed'));
if(!await page.locator('.conversation-options').evaluate(e=>e.open))await page.locator('.conversation-options summary').click();await page.getByLabel('会話のバージョン',{exact:true}).selectOption(original.version_id);await page.waitForFunction(()=>document.querySelectorAll('.bubble').length===6);check('old version is readable and immutable',await page.getByRole('button',{name:'続きの会話を見る（3往復）',exact:true}).isDisabled());
if(!await page.locator('.conversation-options').evaluate(e=>e.open))await page.locator('.conversation-options summary').click();await page.getByLabel('会話のバージョン',{exact:true}).selectOption(extended.version_id);await page.locator('.bubble').nth(11).waitFor();
await page.reload();await open();await page.locator('.bubble').nth(11).waitFor();check('latest extension restores after reload',true);
for(const width of [390,1280]){await page.setViewportSize({width,height:900});check('workspace has no horizontal overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.screenshot({path:path.join(out,'conversation-'+width+'.png'),fullPage:true})}
await page.getByRole('navigation',{name:'メインナビゲーション'}).getByRole('button',{name:'価値観',exact:true}).click();await page.getByRole('button',{name:'安全を選択',exact:true}).click();await page.getByRole('img',{name:'安全の保存済み学習度の時系列グラフ',exact:true}).waitFor();check('time series uses saved events with original evidence',await page.locator('.learning-event-list > details').count()===3);await page.screenshot({path:path.join(out,'history-desktop.png'),fullPage:true});
await page.getByRole('button',{name:'ログアウト',exact:true}).click();await page.getByLabel('参加者ID',{exact:true}).fill('P9002');await page.getByRole('button',{name:'ログイン',exact:true}).click();check('other participant cannot read versions or learning',(await page.request.get(base+'/api/conversations/'+root)).status()===404&&(await get('/values/history')).length===0);
check('no browser runtime errors',errors.length===0);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}catch(e){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});throw e}finally{await browser.close()}
