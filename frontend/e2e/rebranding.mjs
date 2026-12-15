// Branding and PWA checks against synthetic localhost only.
import {chromium} from 'playwright';
import fs from 'node:fs/promises';
const base=process.env.PWA_BASE_URL||'http://localhost:18097';
if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local demo only');
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const context=await browser.newContext({viewport:{width:390,height:844}});
const page=await context.newPage();page.setDefaultTimeout(20000);
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));
function check(name,value){if(!value)throw Error(name);checks.push(name)}
try{
  if(!(await (await page.request.get(base+'/api/config')).json()).demo)throw Error('Synthetic demo required');
  await page.goto(base);await page.getByRole('heading',{name:'おかえりなさい'}).waitFor();
  check('browser title',await page.title()==='ShovelMe');
  check('login header brand',await page.locator('.wordmark').innerText()==='ShovelMe');
  check('Apple home-screen name',await page.locator('meta[name="apple-mobile-web-app-title"]').getAttribute('content')==='ShovelMe');
  const manifest=await (await page.request.get(new URL(await page.locator('link[rel="manifest"]').getAttribute('href'),base).href)).json();
  check('PWA installation and short names',manifest.name==='ShovelMe'&&manifest.short_name==='ShovelMe');
  check('Japanese introduction',manifest.description.includes('しゃべルミー'));
  check('PWA URL independence',manifest.start_url==='/'&&manifest.scope==='/'&&manifest.icons.every(i=>i.src.startsWith('/')));
  await page.evaluate(()=>navigator.serviceWorker.ready);
  check('service worker registers',await page.evaluate(()=>navigator.serviceWorker.getRegistration().then(r=>Boolean(r?.active))));
  for(const width of [390,1280]){
    await page.setViewportSize({width,height:900});
    check('header fits '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  }
  await page.getByRole('button',{name:'新規登録',exact:true}).click();
  await page.getByLabel('氏名・表示名（必須）',{exact:true}).waitFor();
  check('registration header brand',await page.locator('.wordmark').innerText()==='ShovelMe');
  await page.reload();await page.getByRole('heading',{name:'おかえりなさい'}).waitFor();
  await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();
  await page.locator('.dialogue-card').nth(2).waitFor();check('daily conversations retained',await page.locator('.dialogue-card').count()===3);
  for(const name of ['価値観','履歴']){
    await page.getByRole('navigation',{name:'メインナビゲーション'}).getByRole('button',{name,exact:true}).click();
    check(name+' header brand',await page.locator('.wordmark').innerText()==='ShovelMe');
  }
  await page.getByRole('button',{name:'ログアウト',exact:true}).click();
  await page.getByRole('button',{name:'管理者ログイン',exact:true}).click();
  await page.getByLabel('管理者パスワード',{exact:true}).fill('local-demo-admin');await page.getByRole('button',{name:'ログイン',exact:true}).click();
  await page.getByRole('heading',{name:'管理コンソール'}).waitFor();
  await page.getByRole('button',{name:'利用状況',exact:true}).click();await page.getByRole('heading',{name:'P9001 の利用状況'}).waitFor();
  check('legacy usage labels shown with new brand',(await page.locator('.admin-console').innerText()).includes('ShovelMe 訂正数'));
  await page.getByRole('button',{name:'訂正・履歴',exact:true}).click();
  check('legacy history filter label has new brand',await page.getByRole('option',{name:'ShovelMe対話',exact:true}).getAttribute('value')==='My Avatar対話');
  const request=page.waitForRequest(r=>r.url().includes('/admin/console/history?')&&new URL(r.url()).searchParams.get('kinds')==='My Avatar対話');
  await page.getByLabel('履歴の種類',{exact:true}).selectOption('My Avatar対話');await request;
  await page.locator('.record').first().waitFor();
  check('legacy filter still returns saved conversations',await page.locator('.record').count()>0);
  check('no old brand in application-owned admin labels',!(await page.locator('.admin-console').innerText()).includes('My Avatar'));
  check('no browser runtime errors',errors.length===0);
  await fs.writeFile('../.local_transfer/shovelme_browser_brand.json',JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));
  console.log(JSON.stringify({passed:checks.length,checks}));
}finally{await browser.close()}
