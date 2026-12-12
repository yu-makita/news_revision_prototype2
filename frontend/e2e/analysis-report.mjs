import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/analysis_report');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const page=await browser.newPage({viewport:{width:390,height:900},serviceWorkers:'block'});page.setDefaultTimeout(20000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));const check=(s,v)=>{if(!v)throw Error(s);checks.push(s)};
const get=async p=>(await page.request.get(base+'/api'+p)).json();
const values=async()=>page.getByRole('navigation',{name:'メインナビゲーション'}).getByRole('button',{name:'価値観',exact:true}).click();
try{
 if(!(await get('/config')).demo)throw Error('Synthetic demo required');
 await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.locator('.dialogue-card').first().click();await page.locator('.bubble').nth(5).waitFor();
 const root=(await get('/today')).conversations[0].id;
 await page.locator('.turn[data-turn-index="1"]').getByRole('button',{name:'私っぽい',exact:true}).click();
 await page.locator('.turn[data-turn-index="3"]').getByRole('button',{name:'発言を訂正',exact:true}).click();const text='その代わりレストランを探してくれると助かります！';
 await page.getByLabel('あなたの言葉で',{exact:true}).fill(text);await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});
 await page.getByRole('button',{name:/^AIに学習させる/}).click();await page.waitForFunction(()=>document.querySelector('.learning-result')?.textContent.includes('価値観分析が完了'));
 const disclosure=page.locator('.value-report-disclosure').filter({has:page.locator('summary',{hasText:'安全の詳細'})}).first();
 check('value reports collapsed initially',!await disclosure.evaluate(e=>e.open));await disclosure.locator('summary').first().click();
 check('correction and approval have distinct reports',await disclosure.getByText('承認された判断',{exact:true}).count()===1&&await disclosure.getByText('訂正内容の比較',{exact:true}).count()===1);
 check('exact corrected text and original comparison shown',(await disclosure.textContent()).includes(text)&&(await disclosure.textContent()).includes('元のAI発言'));
 check('actual calculation inputs visible',(await disclosure.textContent()).includes('分子=')&&(await disclosure.textContent()).includes('0.4Q')&&(await disclosure.textContent()).includes('同文グループ'));
 for(const width of [320,390,1280]){await page.setViewportSize({width,height:900});check('expanded report no horizontal overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await disclosure.scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'report-'+width+'.png')})}
 const history=await get('/values/history');await values();await page.getByRole('button',{name:'安全を選択',exact:true}).click();await page.locator('.learning-timeline circle').last().waitFor();
 const safety=history.filter(e=>e.value==='安全');const plotted=await page.locator('.learning-timeline circle').evaluateAll(es=>es.map(e=>Number(e.getAttribute('data-learning'))));
 check('real synthetic saved history equals plotted learning',JSON.stringify(plotted)===JSON.stringify([...new Map(safety.map(e=>[e.evidence.confirmation_id||e.source_id,e.after.learning])).values()]));
 check('event list collapsed initially',!await page.locator('.learning-event-list').evaluate(e=>e.open));
 await page.locator('.learning-timeline circle').last().click();await page.getByRole('region',{name:'選択した学習イベント'}).waitFor();check('point click exposes linked evidence',(await page.getByRole('region',{name:'選択した学習イベント'}).textContent()).includes(text));
 await page.getByLabel('学習イベントを選択',{exact:true}).selectOption('0');check('event selection supports first approval',(await page.getByRole('region',{name:'選択した学習イベント'}).textContent()).includes('私っぽい'));
 const profiles=await get('/values');const p=(v,n,version='evidence-coverage-2')=>({...profiles.find(p=>p.value===v),learning:n,learning_version:version});
 const event=(id,v,n,time,version='evidence-coverage-2')=>({source_id:id,value:v,before:p(v,65,version),after:p(v,n,version),created_at:time,evidence:{kind:'correction',text:'合成の保存済み判断根拠',confirmation_id:'batch-'+id},active:true});
 const fixture=[event('old','自主性',20,'2026-12-09T00:00:00Z','legacy-1'),event('missing','自主性',null,'2026-12-10T00:00:00Z'),event('one','自主性',65,'2026-12-10T01:00:00Z'),event('two','自主性',68.75,'2026-12-10T02:00:00Z'),event('benevolence','博愛',62.38,'2026-12-10T02:00:00Z'),event('power','権力',0,'2026-12-10T02:00:00Z')];
 await page.route('**/api/values/history',route=>route.fulfill({json:fixture}));await page.route('**/api/values',route=>route.fulfill({json:profiles.map(p=>p.value==='自主性'?{...p,learning:68.75}:p.value==='博愛'?{...p,learning:62.38}:p)}));
 await page.reload();await page.locator('.dialogue-card').first().waitFor();await values();await page.getByRole('button',{name:'自主性を選択',exact:true}).click();await page.locator('circle[data-learning="68.75"]').waitFor();
 check('missing is never a zero point',await page.locator('.learning-timeline circle[data-learning="0"]').count()===0&&(await page.locator('.learning-history').textContent()).includes('学習度データなし：1件'));
 check('old and new series never joined',await page.locator('.learning-timeline polyline').count()===1&&await page.locator('polyline[data-series="evidence-coverage-2"]').count()===1);
 await page.locator('circle[data-learning="68.75"]').click();check('actual 65 to 68.75 event detail',(await page.getByRole('region',{name:'選択した学習イベント'}).textContent()).includes('65% → 68.75%'));
 for(const width of [320,390,1280]){await page.setViewportSize({width,height:900});check('timeline no overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.locator('.learning-history').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'graph-'+width+'.png')})}
 await page.getByRole('button',{name:'博愛を選択',exact:true}).click();await page.locator('circle[data-learning="62.38"]').waitFor();check('correct benevolence series',await page.locator('.learning-timeline circle').count()===1);
 await page.getByRole('button',{name:'権力を選択',exact:true}).click();await page.locator('circle[data-learning="0"]').waitFor();check('actual zero remains zero with explicit explanation',(await page.locator('.learning-history').textContent()).includes('記録は実際に0%'));
 await page.reload();await page.locator('.dialogue-card').first().waitFor();await values();await page.getByRole('button',{name:'自主性を選択',exact:true}).click();await page.locator('circle[data-learning="68.75"]').waitFor();check('reload keeps exact stored history',true);
 check('no runtime errors',errors.length===0);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}catch(e){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});throw e}finally{await browser.close()}
