// Synthetic localhost only. Reproduces extension followed by an early correction.
import {chromium} from 'playwright';
import fs from 'node:fs/promises';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local demo only');
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});const page=await browser.newPage({viewport:{width:390,height:844},serviceWorkers:'block'});page.setDefaultTimeout(25000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));function check(name,ok){if(!ok)throw Error(name);checks.push(name)}
const get=async path=>(await page.request.get(base+'/api'+path)).json();
const turn=n=>page.locator(`.turn[data-turn-index="${n}"]`);
async function bubbles(n){await page.waitForFunction(n=>document.querySelectorAll('.chat .bubble').length===n,n)}
async function chooseVersion(id){if(!await page.locator('.conversation-options').evaluate(el=>el.open))await page.getByText('会話のバージョン・更新設定',{exact:true}).click();await page.getByLabel('会話のバージョン',{exact:true}).selectOption(id)}
try{
 if(!(await get('/config')).demo)throw Error('Synthetic demo required');await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.locator('.dialogue-card').first().click();await bubbles(6);
 const root=(await get('/today')).conversations[0].id,original=await get('/conversations/'+root);
 await page.getByRole('button',{name:'続きの会話を見る（3往復）',exact:true}).click();await bubbles(12);const extended=await get('/conversations/'+root);
 check('six original messages extend to twelve in a separate version',extended.messages.length===12&&extended.versions.length===2&&JSON.stringify(extended.messages.slice(0,6))===JSON.stringify(original.messages));
 await turn(9).getByRole('button',{name:'私っぽい',exact:true}).click();await page.getByText('未確定の訂正・肯定評価：1件',{exact:true}).waitFor();await page.getByRole('button',{name:/^AIに学習させる/}).click();await page.locator('.learning-panel').getByText(/分析完了 1\/1件/).waitFor();const learning=await get('/values/history');check('later approval has real saved learning history',learning.length===10);
 const correction='私は引き受ける前に、相手がどこまで対応できるか具体的に確認したい。';await turn(1).getByRole('button',{name:'発言を訂正',exact:true}).click();await page.getByLabel('あなたの言葉で',{exact:true}).fill(correction);await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});
 const pending=await get('/conversations/'+root);const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/versions')&&r.request().method()==='POST'),page.locator('.message-update[data-message-turn="1"]').getByRole('button',{name:'ここからの会話の更新',exact:true}).click()]);check('revision request succeeds',response.ok());const revised=await response.json();await bubbles(12);
 check('revision replaces the old suffix without appending another conversation',revised.messages.length===12&&revised.versions.length===3&&await page.locator('.chat').count()===1);
 check('prefix IDs remain and regenerated suffix IDs are all new',JSON.stringify(revised.messages.slice(0,2))===JSON.stringify(extended.messages.slice(0,2))&&revised.messages.slice(2).every(m=>!extended.messages.some(old=>old.id===m.id)));
 check('opening occurs only once in the displayed conversation',await page.locator('.chat .bubble').filter({hasText:original.messages[0].text}).count()===1);
 check('exact correction remains in its original bubble',await turn(1).locator('.corrected-text').textContent()===correction);
 check('later approval and all learning records stay saved',JSON.stringify(await get('/values/history'))===JSON.stringify(learning)&&revised.feedback_history.some(e=>pending.feedback_history.some(old=>old.id===e.id&&old.kind==='affirmation')));
 await page.getByText('会話のバージョン・更新設定',{exact:true}).click();const versions=page.getByLabel('会話のバージョン',{exact:true});
 check('all original extension and revision versions remain selectable',(await versions.locator('option').allTextContents()).join('|')==='1 · 元の会話|2 · 続き追加|3 · 訂正から更新');
 await chooseVersion(original.version_id);await bubbles(6);check('original version displays only its six messages',await page.locator('.chat .bubble').count()===6);
 await chooseVersion(extended.version_id);await bubbles(12);check('extended version is not mixed with revised suffix',JSON.stringify((await get('/conversations/'+root+'?version_id='+extended.version_id)).messages)===JSON.stringify(extended.messages));
 await chooseVersion(revised.version_id);await bubbles(12);check('switching back to latest replaces rather than merges versions',await page.locator('.chat .bubble').count()===12);
 await page.reload();await page.locator('.dialogue-card').first().click();await bubbles(12);check('reloading restores the saved revision only',JSON.stringify((await get('/conversations/'+root)).messages)===JSON.stringify(revised.messages));
 for(const width of [320,390,1280]){await page.setViewportSize({width,height:900});check('no horizontal overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))}
 check('no browser runtime errors',errors.length===0);await fs.writeFile('../.local_transfer/extend_then_revise_browser.json',JSON.stringify({passed:checks.length,checks},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}finally{await browser.close()}
