import {chromium} from 'playwright';
import fs from 'node:fs/promises';
const base=process.env.PWA_BASE_URL||'http://127.0.0.1:18084';if(!['127.0.0.1','localhost'].includes(new URL(base).hostname))throw Error('Local demo only');
const browser=await chromium.launch({headless:true,...(process.env.PWA_CHROME_EXECUTABLE?{executablePath:process.env.PWA_CHROME_EXECUTABLE}:{})});
const page=await browser.newPage({viewport:{width:390,height:844},serviceWorkers:'block'});page.setDefaultTimeout(15000);
const checks=[];const errors=[];page.on('pageerror',e=>errors.push(e.message));
function check(s,v){if(!v)throw Error(s);checks.push(s)}
const get=async p=>(await page.request.get(base+'/api'+p)).json();
const nav=async n=>page.getByRole('navigation').getByRole('button',{name:n,exact:true}).click();
try{
 check('synthetic demo only',(await get('/config')).demo);
 await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.locator('.dialogue-card').nth(2).waitFor();
 check('initial cards unmarked',await page.locator('.dialogue-done').count()===0);
 await page.getByRole('button',{name:'ユーザー情報を変更',exact:true}).click();await page.getByRole('heading',{name:'ユーザー情報の変更'}).waitFor();
 await page.getByLabel('氏名・表示名（必須）',{exact:true}).fill('プロフィール更新テスト');await page.getByLabel('年齢（任意）',{exact:true}).fill('45');await page.getByRole('button',{name:'変更を保存',exact:true}).click();await page.getByRole('status').filter({hasText:'ユーザー情報を保存しました。'}).waitFor();
 await page.reload();await page.getByRole('button',{name:'ユーザー情報を変更',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('input[placeholder="実名またはニックネーム"]')?.value==='プロフィール更新テスト');check('profile survives reload',(await get('/profile')).profile.age===45);
 await nav('対話');await page.locator('.dialogue-card').nth(2).waitFor();
 for(let i=0;i<3;i++){
  await page.locator('.dialogue-card').nth(i).click();await page.locator('.bubble').nth(5).waitFor();
  if(i===0){await page.getByRole('button',{name:'発言を訂正',exact:true}).first().click();await page.getByLabel('あなたの言葉で',{exact:true}).fill('私はまず相手の都合を確かめたいです。');await page.getByRole('button',{name:'訂正の下書きを保存',exact:true}).click();await page.getByRole('dialog').waitFor({state:'hidden'});}else await page.getByRole('button',{name:'私っぽい',exact:true}).first().click();
  await page.waitForFunction(async n=>(await (await fetch('/api/today')).json()).conversations.filter(c=>c.engaged).length===n,i+1);
  await nav('対話');await page.waitForFunction(n=>document.querySelectorAll('.dialogue-done').length===n,i+1);
  check('saved feedback marks '+(i+1)+' conversations',await page.locator('.dialogue-done').count()===i+1);
  if(i<2)check('partial is green without complete',await page.locator('.dialogue-complete').count()===0);
 }
 check('all three rainbow complete',await page.locator('.dialogue-complete').count()===3);
 await page.reload();await page.locator('.dialogue-complete').nth(2).waitFor();check('completion survives reload',true);
 await nav('履歴');await page.locator('.calendar-day .rainbow').waitFor();check('calendar rainbow day',await page.locator('.calendar-day .rainbow').count()===1);check('empty days small gray dots',await page.locator('.calendar-day .zero').count()>20);
 await page.locator('.calendar-day').first().click();check('tap day shows date',await page.getByRole('heading',{name:/01 の対話/}).count()===1);
 await page.getByRole('button',{name:'前の月',exact:true}).click();await page.waitForFunction(()=>!document.querySelector('.calendar-day[aria-label*="未取得"]'));check('previous month no fake completion',await page.locator('.calendar-day .rainbow').count()===0);
 await page.getByRole('button',{name:'次の月',exact:true}).click();await page.locator('.calendar-day .rainbow').waitFor();
 check('scheduled growth is not standalone growth',await page.getByRole('region',{name:'成長対話の履歴'}).locator('.history-card').count()===0);
 const session=await get('/session');const growth=await page.request.post(base+'/api/growth',{headers:{Origin:base,'X-CSRF-Token':session.csrf},data:{value:'権力',request_id:crypto.randomUUID()}});check('standalone growth can still be created',growth.ok());
 await nav('対話');await nav('履歴');await page.getByRole('region',{name:'成長対話の履歴'}).locator('.history-card').waitFor();check('standalone growth listed separately',await page.getByRole('region',{name:'成長対話の履歴'}).locator('.history-card').count()===1);check('growth does not change daily completion',(await get('/history/calendar?month='+(await get('/today')).day.slice(0,7))).days[0].completed===3);
 check('mobile no horizontal overflow',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await fs.mkdir('.local_transfer/activity_profile',{recursive:true});await page.screenshot({path:'.local_transfer/activity_profile/calendar-mobile.png',fullPage:true});
 await page.setViewportSize({width:1280,height:900});check('desktop no horizontal overflow',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.screenshot({path:'.local_transfer/activity_profile/calendar-desktop.png',fullPage:true});
 await nav('対話');await page.locator('.dialogue-complete').nth(2).waitFor();await page.screenshot({path:'.local_transfer/activity_profile/today-desktop.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});await page.getByRole('button',{name:'ユーザー情報を変更',exact:true}).click();await page.getByRole('button',{name:'変更を保存',exact:true}).waitFor();check('mobile profile no horizontal overflow',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.screenshot({path:'.local_transfer/activity_profile/profile-mobile.png',fullPage:true});
 check('no browser errors',errors.length===0);console.log(JSON.stringify({checks,errors},null,2));
}finally{await browser.close()}
