// Synthetic demo only; device deliberately uses a non-Japan timezone.
import {chromium} from 'playwright';
import fs from 'node:fs/promises';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';
if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const context=await browser.newContext({viewport:{width:390,height:844},timezoneId:'America/Los_Angeles'});
const page=await context.newPage(),checks=[];
function check(name,ok){if(!ok)throw Error(name);checks.push(name)}
try{
 if(!(await (await page.request.get(base+'/api/config')).json()).demo)throw Error('Synthetic demo only');
 await page.route('**/api/admin/console/users/P9001',route=>route.fulfill({json:{profile:{user_id:'P9001',created_at:'2026-12-10T00:00:00',updated_at:'2026-12-10T00:00:00Z',nested:[{confirmed_at:'2026-12-10T00:00:00+00:00'}]}}}));
 await page.goto(base);await page.getByRole('button',{name:'管理者ログイン',exact:true}).click();await page.getByLabel('管理者パスワード',{exact:true}).fill('local-demo-admin');await page.getByRole('button',{name:'ログイン',exact:true}).click();
 await page.getByRole('heading',{name:'登録情報と現在の話し方'}).waitFor();
 const panel=page.locator('section.panel').filter({has:page.getByRole('heading',{name:'登録情報と現在の話し方'})});
 await panel.getByText('2026/12/10 0:00:00 JST',{exact:true}).waitFor();
 check('naive timestamp remains midnight Japan on a Los Angeles device',await panel.getByText('2026/12/10 0:00:00 JST',{exact:true}).count()===1);
 check('explicit UTC timestamps convert to Japan in nested arrays too',await panel.getByText('2026/12/10 9:00:00 JST',{exact:true}).count()===2);
 check('UTC checkbox removed',await page.getByText('UTCも表示',{exact:true}).count()===0);
 check('timezone interpretation selector removed',await page.getByLabel('未指定日時の解釈',{exact:true}).count()===0);
 check('raw UTC timestamps are not displayed',!(await panel.innerText()).includes('00:00:00Z'));
 check('mobile has no horizontal overflow',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await page.setViewportSize({width:1280,height:900});
 check('desktop has no horizontal overflow',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 const requests=[];page.on('request',r=>{if(r.url().includes('/admin/console/history'))requests.push(r.url())});
 await Promise.all([page.waitForResponse(r=>r.url().includes('/admin/console/history')&&r.status()===200),page.getByRole('button',{name:'訂正・履歴',exact:true}).click()]);await page.getByLabel('履歴の種類',{exact:true}).waitFor();
 check('history requests use fixed Japan interpretation',requests.some(url=>new URL(url).searchParams.get('naive_zone')==='Asia/Tokyo'));
 check('history also has no timezone controls',await page.getByText('UTCも表示',{exact:true}).count()===0&&await page.getByLabel('未指定日時の解釈',{exact:true}).count()===0);
 await fs.writeFile('../.local_transfer/jst_browser_results.json',JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}finally{await browser.close()}
