import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/learning_axis');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const page=await browser.newPage({viewport:{width:390,height:900},serviceWorkers:'block'});page.setDefaultTimeout(20000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));const check=(s,v)=>{if(!v)throw Error(s);checks.push(s)};
const get=async p=>(await page.request.get(base+'/api'+p)).json();
const nav=async name=>page.getByRole('navigation',{name:'メインナビゲーション'}).getByRole('button',{name,exact:true}).click();
const xs=()=>page.locator('.learning-timeline circle').evaluateAll(es=>es.map(e=>Number(e.getAttribute('cx'))));
try{
 if(!(await get('/config')).demo)throw Error('Synthetic demo required');
 await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.locator('.dialogue-card').first().click();await page.locator('.bubble').nth(5).waitFor();
 await page.locator('.turn[data-turn-index="1"]').getByRole('button',{name:'私っぽい',exact:true}).click();await page.locator('.turn[data-turn-index="3"]').getByRole('button',{name:'発言を訂正',exact:true}).click();await page.getByLabel('あなたの言葉で',{exact:true}).fill('準備の役割を相手と分けておきたい。');await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});await page.getByRole('button',{name:/^AIに学習させる/}).click();await page.waitForFunction(async()=>{const r=await fetch('/api/values/history');return (await r.json()).length===20});
 await page.locator('.turn[data-turn-index="5"]').getByRole('button',{name:'私っぽい',exact:true}).click();await page.getByRole('button',{name:/^AIに学習させる/}).click();await page.waitForFunction(async()=>{const r=await fetch('/api/values/history');return (await r.json()).length===30});
 const history=await get('/values/history');await nav('価値観');await page.getByRole('button',{name:'安全を選択',exact:true}).click();await page.locator('.learning-timeline circle').nth(1).waitFor();
 check('count is default',await page.locator('.learning-axis').count()===0&&await page.getByRole('radio',{name:'日時',exact:true}).count()===0);check('30 audit rows and 3 feedback records become 2 confirmation events',history.length===30&&await page.locator('.learning-timeline circle').count()===2);
 await page.locator('.learning-timeline circle').first().click();const selected=page.getByRole('region',{name:'選択した学習イベント'});
 check('one event includes correction and approval separately',(await selected.textContent()).includes('訂正 1件・私っぽい 1件')&&(await selected.textContent()).includes('準備の役割を相手と分けておきたい。'));
 check('event carries saved first before and final after',(await selected.textContent()).includes('0% → 16%'));
 const profiles=await get('/values');const p=(value,n,version='evidence-coverage-2')=>({...profiles.find(p=>p.value===value),learning:n,learning_version:version});
 const times=['2026-12-10T00:00:00Z','2026-12-10T00:01:00Z','2026-12-10T06:00:00Z'];
 const fixture=profiles.flatMap(v=>times.map((time,i)=>({source_id:'source-'+i,value:v.value,before:p(v.value,10+i*10),after:p(v.value,20+i*10),created_at:time,evidence:{kind:i===1?'affirmation':'correction',text:'合成根拠'+i,confirmation_id:'batch-'+i,confirmed_at:time},active:true})));
 await page.route('**/api/values/history',route=>route.fulfill({json:fixture}));await page.reload();await page.locator('.dialogue-card').first().waitFor();await nav('価値観');await page.getByRole('button',{name:'安全を選択',exact:true}).click();await page.locator('.learning-timeline circle').nth(2).waitFor();
 check('same-day count points evenly spaced',JSON.stringify(await xs())===JSON.stringify([45,195,345]));
 for(const width of [320,390,1280]){await page.setViewportSize({width,height:900});check('count and switch no overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.locator('.learning-history').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'count-'+width+'.png')})}
 const legacy=fixture.filter(e=>e.value==='安全')[0];fixture.push({...legacy,source_id:'old',created_at:'2026-12-09T00:00:00Z',before:p('安全',5,'legacy-1'),after:p('安全',10,'legacy-1'),evidence:{kind:'correction',text:'確定回数不明の旧記録'}});
 fixture.push({...legacy,source_id:'missing',after:p('安全',null),created_at:'2026-12-10T08:00:00Z',evidence:{kind:'correction',text:'未記録',confirmation_id:'missing'}});
 await page.reload();await page.locator('.dialogue-card').first().waitFor();await nav('価値観');await page.getByRole('button',{name:'安全を選択',exact:true}).click();await page.locator('.learning-timeline circle').nth(2).waitFor();
 check('unknown old operation is not invented as a confirmation',await page.locator('.learning-timeline circle').count()===3&&(await page.locator('.learning-history').textContent()).includes('確定回数には推測で含めません'));
 check('old data retained in collapsed event list',(await page.locator('.learning-event-list').textContent()).includes('確定回数不明の旧記録'));check('missing not plotted as zero',await page.locator('circle[data-learning="0"]').count()===0);check('old and new not connected',await page.locator('polyline[data-series="legacy-1"]').count()===0);
 check('no runtime errors',errors.length===0);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}catch(e){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});throw e}finally{await browser.close()}