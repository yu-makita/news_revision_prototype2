import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/value_selection');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const page=await browser.newPage({viewport:{width:1280,height:900},hasTouch:true,serviceWorkers:'block'});page.setDefaultTimeout(20000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));const check=(s,v)=>{if(!v)throw Error(s);checks.push(s)};
const row=v=>page.getByRole('button',{name:v+'の学習度を選択',exact:true});
async function synced(v){await page.locator('.value-detail h2').filter({hasText:v}).waitFor();check('shared ring row chip detail '+v,await page.getByRole('button',{name:v+'を選択',exact:true}).getAttribute('aria-pressed')==='true'&&await row(v).getAttribute('aria-pressed')==='true'&&await page.locator('.chips').getByRole('button',{name:v,exact:true}).getAttribute('aria-pressed')==='true');check('ring has selected black outline '+v,await page.getByRole('button',{name:v+'を選択',exact:true}).locator('path').first().getAttribute('stroke')==='#202938');check('details and criteria use selected value '+v,(await page.locator('.value-detail').textContent()).includes(v+'の合成判断傾向'))}
try{
 if(!(await(await page.request.get(base+'/api/config')).json()).demo)throw Error('Synthetic demo required');
 await page.route('**/api/values',async route=>{const response=await route.fetch(),profiles=await response.json();await route.fulfill({json:profiles.map((p,i)=>({...p,score:50+i,learning:p.value==='権力'?0:10+i*5,interpretation:p.value+'の合成判断傾向',conditions:[p.value+'の合成条件']}))})});
 await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.getByRole('navigation',{name:'メインナビゲーション'}).getByRole('button',{name:'価値観',exact:true}).click();await row('博愛').waitFor();
 await row('博愛').locator('.value-learning-name').click();await synced('博愛');
 await row('自主性').locator('.value-learning-track').click();await synced('自主性');
 await row('安全').locator('.value-learning-number').click();await synced('安全');
 await row('権力').click();await synced('権力');check('zero percent row enabled',(await row('権力').textContent()).includes('0%')&&await row('権力').isEnabled());
 await row('同調').focus();await page.keyboard.press('Enter');await synced('同調');await row('快楽').focus();await page.keyboard.press('Space');await synced('快楽');
 await page.getByRole('button',{name:'伝統を選択',exact:true}).click();await synced('伝統');await page.locator('.chips').getByRole('button',{name:'刺激',exact:true}).click();await synced('刺激');
 await page.setViewportSize({width:390,height:900});await row('博愛').tap();await synced('博愛');check('mobile touch row target at least 44px',(await row('博愛').boundingBox()).height>=44);
 for(const width of [320,390,1280]){await page.setViewportSize({width,height:900});check('value panel no horizontal overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.locator('.values-visuals').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'selected-'+width+'.png')})}
 let target;await page.route('**/api/growth',route=>{target=route.request().postDataJSON().value;return route.fulfill({status:503,json:{detail:'合成検証のため生成を実行しません。'}})});await page.getByRole('button',{name:'この価値観を深掘りする対話を見る',exact:true}).click();await page.getByRole('alert').waitFor();check('growth uses shared selected value',target==='博愛');check('no runtime errors',errors.length===0);
 await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}catch(e){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});throw e}finally{await browser.close()}
