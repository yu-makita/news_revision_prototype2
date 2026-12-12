import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/free_growth_ui');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const page=await browser.newPage({viewport:{width:390,height:900},serviceWorkers:'block'});page.setDefaultTimeout(20000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));const check=(s,v)=>{if(!v)throw Error(s);checks.push(s)};
const get=async p=>(await page.request.get(base+'/api'+p)).json();
try{
 if(!(await get('/config')).demo)throw Error('Synthetic demo required');
 await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.getByRole('navigation',{name:'メインナビゲーション'}).getByRole('button',{name:'価値観',exact:true}).click();await page.getByRole('button',{name:'権力の学習度を選択',exact:true}).click();
 let request;page.on('request',r=>{if(r.url().endsWith('/api/growth'))request=r.postDataJSON()});await page.getByRole('button',{name:'この価値観を深掘りする対話を見る',exact:true}).click();await page.locator('.bubble').nth(5).waitFor();
 const roots=(await get('/history')).filter(c=>c.mode==='growth'),root=roots[0].id,original=await get('/conversations/'+root);
 check('growth request retains selected value',request.value==='権力');check('generated growth opens with 6 turns',original.messages.length===6&&original.target_value==='権力');check('three avatar utterances editable',await page.getByRole('button',{name:'発言を訂正',exact:true}).count()===3);check('fiction label visible',original.summary.includes('仮の場面'));
 await page.locator('.turn[data-turn-index="1"]').getByRole('button',{name:'私っぽい',exact:true}).click();await page.locator('.turn[data-turn-index="3"]').getByRole('button',{name:'発言を訂正',exact:true}).click();const text='プロジェクターの予約順を変える前に、利用者にも確認したい。';await page.getByLabel('あなたの言葉で',{exact:true}).fill(text);await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});await page.getByRole('button',{name:/^AIに学習させる/}).click();await page.waitForFunction(()=>document.querySelector('.learning-result')?.textContent.includes('価値観分析が完了'));
 check('correction and approval learn on generated story',(await get('/conversations/'+root)).feedback.filter(e=>e.state==='confirmed').length===2);check('actual learning result is available',await page.locator('.learning-result > table').count()>0);
 await page.getByRole('button',{name:'続きの会話を見る（3往復）',exact:true}).click();await page.locator('.bubble').nth(11).waitFor();check('new story extends by 6 turns',(await get('/conversations/'+root)).messages.length===12);check('corrected text retained after extension',await page.locator('.corrected-text').filter({hasText:text}).count()===1);
 for(const width of [390,1280]){await page.setViewportSize({width,height:900});check('free growth no horizontal overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.screenshot({path:path.join(out,'free-growth-'+width+'.png'),fullPage:true})}
 check('no runtime errors',errors.length===0);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}catch(e){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});throw e}finally{await browser.close()}
