// Read-only check against the local real API: every mutation is blocked here.
import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base='http://127.0.0.1:8000',out=path.resolve(import.meta.dirname,'../../.local_transfer/public_access_live');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
const page=await browser.newPage({viewport:{width:390,height:900},serviceWorkers:'block'});page.setDefaultTimeout(20000);const requests=[];
await page.route('**/api/**',route=>{const r=route.request();requests.push({method:r.method(),path:new URL(r.url()).pathname});return r.method()==='GET'?route.continue():route.abort()});
try{
 await page.goto(base);await page.getByRole('button',{name:'新規登録',exact:true}).click();await page.getByLabel('氏名・表示名（必須）',{exact:true}).waitFor();
 if(await page.getByRole('radio').count()!==6)throw Error('Speech options missing');
 await page.screenshot({path:path.join(out,'registration-390.png'),fullPage:true});
 await page.getByRole('button',{name:'← ログイン画面に戻る',exact:true}).click();await page.getByRole('button',{name:'参加者IDをお忘れの方',exact:true}).click();await page.getByLabel('氏名・表示名',{exact:true}).waitFor();await page.getByLabel('年齢',{exact:true}).waitFor();
 await page.screenshot({path:path.join(out,'recovery-390.png')});if(requests.some(r=>r.method!=='GET'))throw Error('Unexpected mutation');
 await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:true,read_only:true,requests},null,2));console.log(JSON.stringify({passed:true,read_only:true,requests}));
}finally{await browser.close()}
