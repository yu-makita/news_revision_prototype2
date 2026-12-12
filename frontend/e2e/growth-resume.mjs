import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/growth_resume');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const page=await browser.newPage({viewport:{width:390,height:900},serviceWorkers:'block'});page.setDefaultTimeout(20000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));const check=(s,v)=>{if(!v)throw Error(s);checks.push(s)};
const get=async p=>(await page.request.get(base+'/api'+p)).json();
const nav=async()=>page.getByRole('navigation').getByRole('button',{name:'価値観',exact:true}).click();
const grow=async()=>{await page.getByRole('button',{name:'権力の学習度を選択',exact:true}).click();await page.getByRole('button',{name:'この価値観を深掘りする対話を見る',exact:true}).click();await page.locator('.bubble').nth(5).waitFor()};
let detailGets=0;page.on('request',r=>{if(r.method()==='GET'&&/\/api\/conversations\/[^/?]+$/.test(r.url()))detailGets++});
let release;let gate;let fail=false;let held=false;let lastGrowth;
page.on('response',async r=>{if(r.url().endsWith('/api/growth')&&r.ok())lastGrowth=await r.json()});
try{
 if(!(await get('/config')).demo)throw Error('Synthetic only');
 await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await nav();await grow();
 check('new growth renders without a follow-up detail request',detailGets===0);
 const root=lastGrowth.id,original=await get('/conversations/'+root);
 await nav();await grow();check('unreviewed story reused after navigation',lastGrowth.id===root&&lastGrowth.reused);
 await page.reload();await nav();await grow();check('unreviewed story restored after reload',lastGrowth.id===root);
 await page.getByRole('button',{name:'対話を再生成',exact:true}).click();await page.locator('.bubble').nth(5).waitFor();await page.waitForFunction(()=>!document.body.textContent.includes('再生成中'));
 const second=lastGrowth.id;check('explicit regeneration creates another saved root',second!==root);check('regeneration preserves original',(await get('/conversations/'+root)).messages.map(m=>m.text).join()===original.messages.map(m=>m.text).join());
 await nav();await grow();check('newest unreviewed story is resumed',lastGrowth.id===second);
 await page.route('**/api/conversations/*/feedback',async route=>{if(held){held=false;await gate;if(fail)return route.fulfill({status:503,json:{detail:'合成保存失敗'}})}return route.continue()});
 const turn=()=>page.locator('.turn[data-turn-index="1"]');
 const correct=async text=>{await turn().getByRole('button',{name:'発言を訂正',exact:true}).click();await page.getByLabel('あなたの言葉で',{exact:true}).fill(text);await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click()};
 gate=new Promise(r=>release=r);held=true;const text='権限を渡す前に、利用者の希望を確認します。';const start=Date.now();await correct(text);await page.getByRole('dialog').waitFor({state:'hidden'});await turn().getByText(text,{exact:true}).waitFor();const displayMs=Date.now()-start;
 check('draft appears before acknowledgment',(await turn().textContent()).includes('訂正を保存中'));check('learning disabled while saving',await page.getByRole('button',{name:/^AIに学習させる/}).isDisabled());check('draft does not run learning',(await get('/values/history')).length===0);
 await nav();await grow();check('pending draft survives navigation',(await turn().textContent()).includes(text));release();await turn().getByText('訂正保存済み · 学習未確定',{exact:true}).waitFor();check('acknowledgment reconciles returned conversation',!(await turn().textContent()).includes('訂正を保存中'));
 await nav();await grow();check('reviewed story is not automatically resumed',lastGrowth.id!==second);
 gate=new Promise(r=>release=r);held=true;fail=true;const failed='保存失敗時にも入力内容を残したい。';await correct(failed);await turn().getByText(failed,{exact:true}).waitFor();release();await page.getByRole('dialog').waitFor();check('failed correction retains typed draft',await page.getByLabel('あなたの言葉で',{exact:true}).inputValue()===failed);check('failed correction rolls back bubble',await page.locator('.corrected-text').filter({hasText:failed}).count()===0);await page.getByRole('button',{name:'訂正画面を閉じる',exact:true}).click();
 for(const width of [320,390,1280]){await page.setViewportSize({width,height:900});check('no overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.screenshot({path:path.join(out,'layout-'+width+'.png')})}
 check('no runtime errors',errors.length===0);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,display_ms:displayMs},null,2));console.log(JSON.stringify({passed:checks.length,checks,display_ms:displayMs}));
}catch(e){release?.();await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});throw e}finally{await browser.close()}
