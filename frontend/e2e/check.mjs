// Synthetic localhost demo only. Refuses a real-data API before sending login/writes.
import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8000';
if(!['localhost','127.0.0.1','[::1]'].includes(new URL(base).hostname))throw new Error('Local demo only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/pwa_screens');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,...(process.env.PWA_CHROME_EXECUTABLE?{executablePath:process.env.PWA_CHROME_EXECUTABLE}:{})});
const context=await browser.newContext({viewport:{width:390,height:844},reducedMotion:'reduce'});
const page=await context.newPage();page.setDefaultTimeout(20000);
const checks=[];const errors=[];page.on('pageerror',e=>errors.push(e.message));
function check(name,condition){if(!condition)throw new Error(name);checks.push(name)}
async function shot(name){await page.screenshot({path:path.join(out,name+'.png'),fullPage:true})}
async function login(uid){await page.getByLabel('参加者ID',{exact:true}).fill(uid);await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.getByRole('heading',{name:'今日のあなたの分身は？'}).waitFor()}
try{
const config=await (await page.request.get(base+'/api/config')).json();if(!config.demo)throw new Error('Synthetic demo API required');
await page.goto(base);await page.getByRole('heading',{name:'おかえりなさい'}).waitFor();await shot('login-mobile');
await login('P9001');await page.locator('.dialogue-card').nth(2).waitFor();
check('three pre-generated conversations',await page.locator('.dialogue-card').count()===3);
check('mobile has no horizontal overflow',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
await shot('today-mobile');
const today=await (await page.request.get(base+'/api/today')).json();const cid=today.conversations[0].id;
const original=await (await page.request.get(base+'/api/conversations/'+cid)).json();
await page.locator('.dialogue-card').first().click();await page.locator('.bubble').nth(5).waitFor();
check('six short messages and three correction buttons',await page.locator('.bubble').count()===6&&await page.getByRole('button',{name:/発言を訂正/}).count()===3&&original.messages.every(m=>Array.from(m.text).length>=1&&Array.from(m.text).length<=120)&&original.messages.some(m=>Array.from(m.text).length<60));
await shot('chat-mobile');
await page.getByRole('button',{name:/発言を訂正/}).first().click();
const draft='私は家族の体調を見て、翌日に無理が残らない予定を選びたいです。';
await page.getByLabel('あなたの言葉で',{exact:true}).fill(draft);
await page.getByRole('button',{name:'AIに回答候補を考えてもらう'}).click();await page.locator('.suggestion').first().waitFor();
const beforeSave=await (await page.request.get(base+'/api/conversations/'+cid)).json();
check('suggestions do not save or learn',beforeSave.corrections.length===original.corrections.length);
await page.getByRole('button',{name:'訂正画面を閉じる'}).click();
await page.getByRole('button',{name:'価値観',exact:true}).click();await page.getByRole('group',{name:'Schwartzの10価値円環'}).waitFor();
await page.getByRole('button',{name:'安全を選択'}).click();await page.getByRole('heading',{name:'安全',exact:true}).waitFor();await shot('values-mobile');
await page.getByRole('button',{name:'対話',exact:true}).click();await page.locator('.dialogue-card').first().click();await page.getByRole('button',{name:/発言を訂正/}).first().click();
check('draft survives navigation',await page.getByLabel('あなたの言葉で',{exact:true}).inputValue()===draft);
await page.getByLabel('理由・補足',{exact:false}).fill('翌日に負担を残したくないからです。');await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();
await page.getByRole('button',{name:/^AIに学習させる/}).click();
await page.locator('.corrected-text').filter({hasText:draft}).waitFor();
await page.waitForFunction(()=>document.querySelector('.saved-correction')?.textContent.includes('次の対話でも参照します'));
const after=await (await page.request.get(base+'/api/conversations/'+cid)).json();const values=await (await page.request.get(base+'/api/values')).json();
check('correction, values and RAG jobs update',after.feedback.length===original.feedback.length+1&&after.feedback.at(-1).rag_status==='done'&&values.find(v=>v.value==='安全').learning>0);
check('original dialogue remains immutable',JSON.stringify(after.messages)===JSON.stringify(original.messages));
check('correction shares bubble with struck original',await page.locator('.bubble.corrected .original-text').count()===1&&await page.locator('.bubble.corrected .corrected-text').innerText()===draft);
await page.reload();await page.locator('.dialogue-card').first().click();await page.locator('.corrected-text').waitFor();
check('saved correction survives reload',await page.locator('.corrected-text').innerText()===draft&&await page.locator('.original-text').innerText()===original.messages[1].text);
await page.locator('.correction-details summary').click();
check('reason and learning evidence remain expandable',await page.locator('.saved-correction').innerText().then(t=>t.includes('翌日に負担を残したくないからです。')&&t.includes('次の対話でも参照します')));
await shot('corrected-chat-mobile');
await page.setViewportSize({width:1280,height:1000});await shot('chat-desktop');
check('desktop uses centered chat layout',await page.locator('.app').evaluate(e=>e.getBoundingClientRect().width<=800&&e.getBoundingClientRect().left>=200));
const manifest=await (await page.request.get(base+'/manifest.webmanifest')).json();check('standalone PWA manifest and icons',manifest.display==='standalone'&&manifest.icons.some(i=>i.sizes==='512x512'));
await page.evaluate(()=>Promise.race([navigator.serviceWorker.ready,new Promise((_,reject)=>setTimeout(()=>reject(new Error('Service worker did not become ready')),15000))]));
const cached=await page.evaluate(async()=>{const urls=[];for(const key of await caches.keys()){for(const r of await (await caches.open(key)).keys())urls.push(new URL(r.url).pathname)}return urls});
check('private API responses are absent from service-worker caches',cached.length>0&&!cached.some(u=>u.startsWith('/api/')));
await context.setOffline(true);await page.reload();await page.getByText(/オフラインです/).waitFor();
check('offline shell does not reveal private conversations',!(await page.locator('body').innerText()).includes(draft));
await context.setOffline(false);await page.reload();await page.getByRole('heading',{name:'今日のあなたの分身は？'}).waitFor();
await page.getByRole('button',{name:'ログアウト',exact:true}).click();await page.getByRole('button',{name:'管理者ログイン',exact:true}).click();
await page.getByLabel('管理者パスワード',{exact:true}).fill('local-demo-admin');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.getByRole('heading',{name:'管理コンソール'}).waitFor();await page.getByRole('button',{name:'対話の事前生成',exact:true}).click();await page.getByRole('heading',{name:'対話の準備'}).waitFor();
await page.getByRole('checkbox',{name:'P9001を事前生成の対象にする'}).uncheck();await page.getByRole('checkbox',{name:'P9002を事前生成の対象にする'}).check();await page.getByRole('button',{name:/対象者を保存/}).click();await page.getByText(/事前生成の対象者を保存しました/).waitFor();
const roster=await (await page.request.get(base+'/api/admin/users')).json();check('administrator selection persists on server',roster.users.filter(u=>u.enabled).map(u=>u.user_id).join(',')==='P9002');
await page.getByLabel('対象ユーザー',{exact:true}).selectOption('P9002');await page.getByRole('button',{name:'3つの対話を生成する'}).click();await page.getByText('✓ 生成した対話を保存しました。',{exact:false}).waitFor();await shot('admin-desktop');
await page.getByRole('button',{name:'ログアウト',exact:true}).click();await page.getByRole('button',{name:'通常ログインに戻る'}).click();await login('P9002');await page.locator('.dialogue-card').nth(2).waitFor();
check('manual generation delivers three stored conversations',await page.locator('.dialogue-card').count()===3);
check('cross-user conversation read is denied',(await page.request.get(base+'/api/conversations/'+cid)).status()===404);
check('new account does not inherit previous private draft',!(await page.locator('body').innerText()).includes(draft));
check('no browser runtime errors',errors.length===0);
await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));
console.log(JSON.stringify({passed:checks.length,checks}));
}catch(error){await shot('failure');await fs.writeFile(path.join(out,'failure.txt'),await page.locator('body').innerText());throw error}
finally{await browser.close()}
