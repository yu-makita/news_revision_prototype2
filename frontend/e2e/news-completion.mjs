// Synthetic localhost only: failure, delayed learning and completion boundaries.
import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8029';
if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Local only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/news_completion');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const page=await browser.newPage({viewport:{width:390,height:844},serviceWorkers:'block'});
const checks=[],errors=[];let fail=true,saves=0,phase='pending',historyFail=false;
page.on('pageerror',e=>errors.push(e.message));
const check=(name,value)=>{if(!value)throw Error(name);checks.push(name)};
try{
if(!(await(await page.request.get(base+'/api/config')).json()).demo)throw Error('Demo required');
await page.route('**/api/news/flows/*/save',async route=>{saves++;if(fail){fail=false;return route.fulfill({status:500,json:{detail:'合成保存失敗'}})}await new Promise(r=>setTimeout(r,500));historyFail=true;await route.continue()});
await page.route('**/api/news/history',async route=>{if(historyFail){historyFail=false;return route.fulfill({status:500,json:{detail:'合成履歴取得失敗'}})}await route.continue()});
await page.route('**/api/news/flows/*/learning',async route=>{const r=await route.fetch(),data=await r.json();if(r.ok())Object.assign(data,{status:phase,rag_status:phase==='completed'?'succeeded':phase==='failed'?'dead':'pending'});await route.fulfill({response:r,json:data})});
await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.getByRole('navigation',{name:'メインナビゲーション'}).getByRole('button',{name:'ニュース',exact:true}).click();
await page.getByRole('button',{name:'ニュースを取得・推薦する',exact:true}).click();await page.locator('.news-preview-button').first().click();await page.getByRole('button',{name:'この記事で進む',exact:true}).click();await page.getByRole('button',{name:'分身AIの意見を生成する',exact:true}).click();
await page.getByRole('slider',{name:'意見の位置',exact:true}).waitFor();
check('new demo news uses axis slider',await page.getByRole('slider',{name:'意見の位置',exact:true}).count()===1);
await page.getByRole('button',{name:'この意見を選ぶ',exact:true}).click();await page.getByRole('button',{name:'確認・訂正へ進む',exact:true}).click();await page.getByRole('radio',{name:'合っている',exact:true}).check();await page.getByLabel('本人の訂正理由・補足',{exact:true}).fill('本人が確認した理由です。');
const save=page.getByRole('button',{name:'この内容で確定して保存する',exact:true});await save.click();await page.getByRole('alert').first().waitFor();check('failed save retains form and input',await save.isVisible()&&await page.getByLabel('本人の訂正理由・補足',{exact:true}).inputValue()==='本人が確認した理由です。');
await save.click();check('second send is disabled in flight',await save.isDisabled());await page.getByRole('heading',{name:'あなたの意見を保存しました',exact:true}).waitFor();await page.getByText('保存しました。AIへの反映は処理中です。',{exact:true}).waitFor();check('saved completion replaces all input forms',await page.locator('.news-review').count()===0&&saves===2);check('pending learning never blocks return',await page.getByRole('button',{name:'ニュースのトップに戻る',exact:true}).isEnabled());
check('participant sees no correction UUID',!(await page.locator('.news-mode').innerText()).match(/訂正ID|correction_id|[a-f0-9]{8}-[a-f0-9]{4}-/i));
check('history refresh failure is reported as saved',await page.getByText('保存は完了しました。履歴一覧を更新できなかったため、後で読み直してください。',{exact:true}).isVisible());
phase='failed';await page.getByText('回答は保存済みです。AIへの反映に失敗しています。',{exact:true}).waitFor();check('automatic polling shows learning failure and preserves original completion',await page.getByRole('button',{name:'保存済み回答の反映を再試行',exact:true}).isVisible());
phase='completed';await page.getByRole('button',{name:'保存済み回答の反映を再試行',exact:true}).click();await page.getByText('AIへの反映が完了しました。',{exact:true}).waitFor();check('retry loads completed result without another save',saves===2);
for(const width of [390,1280]){await page.setViewportSize({width,height:900});check('completion has no horizontal overflow '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.screenshot({path:path.join(out,'completed-'+width+'.png'),fullPage:true})}
await page.getByRole('button',{name:'ニュースのトップに戻る',exact:true}).click();await page.locator('.news-article-grid').waitFor();check('top returns to selectable nine articles',await page.locator('.news-article-grid .news-choice').count()===9);check('top resets scroll',await page.evaluate(()=>scrollY)<5);
await page.getByRole('button',{name:'ニュース履歴',exact:true}).click();await page.getByRole('button',{name:/保存した推薦を開く.*保存済み/}).first().click();await page.getByRole('heading',{name:'あなたの意見を保存しました',exact:true}).waitFor();check('saved history reopens completion without editable form',await page.locator('.news-review').count()===0);
check('no runtime errors',errors.length===0);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}finally{await browser.close()}
