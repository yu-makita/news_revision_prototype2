import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base='http://localhost:8029',out=path.resolve(import.meta.dirname,'../../.local_transfer/avatar_click_timing');
await fs.mkdir(out,{recursive:true});const results=[];
const browser=await chromium.launch({headless:true,executablePath:process.env.PWA_CHROME_EXECUTABLE});
try{
 let user=0;
 for(const value of ['権力','自主性','博愛'])for(const mode of ['before','after']){
  const context=await browser.newContext({viewport:{width:390,height:900},serviceWorkers:'block'}),page=await context.newPage();page.setDefaultTimeout(60000);
  const network=[],errors=[];page.on('pageerror',e=>errors.push(e.message));
  page.on('response',r=>{if(r.url().includes('/api/')&&!r.ok()&&!(r.status()===401&&r.url().endsWith('/api/session')))errors.push('HTTP '+r.status()+' '+new URL(r.url()).pathname)});
  if(mode==='before')await page.route('**/api/config',async route=>{const response=await route.fetch(),data=await response.json();data.capabilities=data.capabilities.filter(c=>c!=='growth_detail');await route.fulfill({response,json:data})});
  const caseId=mode+'-'+value;await page.request.post(base+'/__benchmark_case',{data:{mode,case:caseId}});
  await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P99'+String(++user).padStart(2,'0'));await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.getByRole('navigation').getByRole('button',{name:'価値観',exact:true}).click();await page.getByRole('button',{name:value+'の学習度を選択',exact:true}).click();
  let generation;page.on('response',async r=>{if(new URL(r.url()).pathname==='/api/growth'&&r.ok())generation=await r.json()});
  await page.evaluate(()=>performance.clearResourceTimings());const start=await page.evaluate(()=>performance.now());
  await page.getByRole('button',{name:'この価値観を深掘りする対話を見る',exact:true}).click();await page.locator('.bubble').nth(5).waitFor();await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
  const end=await page.evaluate(()=>performance.now()),resources=await page.evaluate(()=>performance.getEntriesByType('resource').filter(r=>r.name.includes('/api/')).map(r=>({path:new URL(r.name).pathname,ms:r.duration,response_ms:r.responseEnd-r.responseStart,transfer_bytes:r.transferSize})));
  if(errors.length||!generation||generation.reused)throw Error('Expected new successful generation: '+JSON.stringify(errors));
  const detail=await (await page.request.get(base+'/api/conversations/'+generation.id)).json();
  const row={case:caseId,mode,value,click_to_render_ms:end-start,resources,story:detail.summary,messages:detail.messages.map(m=>m.text),model_elapsed_seconds:detail.conversation?.generation_metadata?.elapsed_seconds};
  results.push(row);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({synthetic_only:true,real_gemini:true,real_embedding:true,local_temporary_postgres:true,cases:results},null,2));await page.screenshot({path:path.join(out,mode+'-'+user+'.png')});console.log(JSON.stringify({case:caseId,ms:end-start}));await context.close();
 }
}finally{await browser.close()}
