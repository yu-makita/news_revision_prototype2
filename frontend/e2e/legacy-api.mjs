import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/legacy_api');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const page=await browser.newPage({viewport:{width:390,height:900},serviceWorkers:'block'});page.setDefaultTimeout(20000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));const check=(s,v)=>{if(!v)throw Error(s);checks.push(s)};
const get=async p=>(await page.request.get(base+'/api'+p)).json();
const nav=async()=>page.getByRole('navigation').getByRole('button',{name:'価値観',exact:true}).click();
const grow=async()=>{await page.getByRole('button',{name:'権力の学習度を選択',exact:true}).click();await page.getByRole('button',{name:'この価値観を深掘りする対話を見る',exact:true}).click();await page.locator('.bubble').nth(5).waitFor()};
let release;let gate;let fail=false;let held=false;let lastGrowth;
page.on('response',async r=>{if(r.url().endsWith('/api/growth')&&r.ok())lastGrowth=await r.json()});
try{
 if(!(await get('/config')).demo)throw Error('Synthetic only');
 await page.route('**/api/config',async route=>{const response=await route.fetch();const body=await response.json();delete body.capabilities;await route.fulfill({response,json:body})});
 await page.route('**/api/growth',async route=>{if('regenerate' in route.request().postDataJSON())return route.fulfill({status:422,json:{detail:'入力内容を確認してください。'}});return route.continue()});
 await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await nav();await grow();
 const root=lastGrowth.id;check('growth works against legacy validation',Boolean(root));
 await page.route('**/api/conversations/*/feedback',async route=>{const body=route.request().postDataJSON();if('compact' in body)return route.fulfill({status:422,json:{detail:'入力内容を確認してください。'}});if(held){held=false;await gate;if(fail)return route.fulfill({status:503,json:{detail:'合成保存失敗'}})}return route.continue()});
 const turn=()=>page.locator('.turn[data-turn-index="1"]');
 const correct=async text=>{await turn().getByRole('button',{name:'発言を訂正',exact:true}).click();await page.getByLabel('あなたの言葉で',{exact:true}).fill(text);await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click()};
 gate=new Promise(r=>release=r);held=true;const text='権限を渡す前に、利用者の希望を確認します。';const start=Date.now();await correct(text);await page.getByRole('dialog').waitFor({state:'hidden'});await turn().getByText(text,{exact:true}).waitFor();const displayMs=Date.now()-start;
 check('draft appears before acknowledgment',(await turn().textContent()).includes('訂正を保存中'));check('learning disabled while saving',await page.getByRole('button',{name:/^AIに学習させる/}).isDisabled());check('draft does not run learning',(await get('/values/history')).length===0);
 release();await turn().getByText('訂正保存済み · 学習未確定',{exact:true}).waitFor();check('legacy full response saves correction',true);await page.locator('.turn[data-turn-index="3"]').getByRole('button',{name:'私っぽい',exact:true}).click();await page.locator('.turn[data-turn-index="3"]').getByText('私っぽい · 学習未確定',{exact:true}).waitFor();check('legacy full response saves affirmation',true);check('no generic validation error',await page.getByRole('alert').count()===0);
 for(const width of [320,390,1280]){await page.setViewportSize({width,height:900});check('no overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.screenshot({path:path.join(out,'layout-'+width+'.png')})}
 check('no runtime errors',errors.length===0);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,display_ms:displayMs},null,2));console.log(JSON.stringify({passed:checks.length,checks,display_ms:displayMs}));
}catch(e){release?.();await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});throw e}finally{await browser.close()}
