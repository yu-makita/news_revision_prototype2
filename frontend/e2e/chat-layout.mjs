// Read-only presentation fixtures, intercepted in the browser. No stored rows are edited.
import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8000';
if(!['localhost','127.0.0.1','[::1]'].includes(new URL(base).hostname))throw new Error('Local demo only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/chat_ui_screens');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,...(process.env.PWA_CHROME_EXECUTABLE?{executablePath:process.env.PWA_CHROME_EXECUTABLE}:{})});
// Fixture interception must bypass the SW; the separate regression checks real SW behavior.
const context=await browser.newContext({viewport:{width:390,height:844},serviceWorkers:'block'});const page=await context.newPage();page.setDefaultTimeout(15000);
const checks=[];const errors=[];page.on('pageerror',e=>errors.push(e.message));
function check(name,value){if(!value)throw new Error(name);checks.push(name)}
let icon=null,long=false,consecutive=false;
await page.route('**/api/conversations/*',async route=>{
  if(route.request().method()!=='GET')return route.continue();
  const response=await route.fetch();const data=await response.json();
  data.opponent.avatar_url=icon;
  if(long){data.feedback=[];data.messages[0].text='https://example.test/'+('unbroken'.repeat(200));data.messages[1].text='長い元の発言'.repeat(150);data.corrections=[{id:'layout-only',turn_index:1,text:'長い訂正文です。'.repeat(200),reason:'長い理由'.repeat(200),created_at:'2026-12-10T00:00:00Z',analysis_status:'done',rag_status:'done',learned:'表示テスト',updates:[]}]}
  if(consecutive)data.messages[1].speaker='opponent';
  await route.fulfill({response,json:data});
});
async function open(){await page.reload();await page.locator('.dialogue-card').first().click();await page.locator('.bubble').nth(5).waitFor()}
async function noOverflow(){return page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1&&[...document.querySelectorAll('.bubble')].every(e=>e.scrollWidth<=e.clientWidth+1))}
try{
  const config=await(await page.request.get(base+'/api/config')).json();if(!config.demo)throw new Error('Synthetic demo API required');
  await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.locator('.dialogue-card').first().click();await page.locator('.bubble').nth(5).waitFor();
  check('default icons on opponent only',await page.locator('.opponent .chat-avatar').count()===3&&await page.locator('.avatar .chat-avatar').count()===0);
  check('default icon loads',await page.locator('.chat-avatar').first().evaluate(async e=>{await e.decode();return e.naturalWidth>0&&e.src.endsWith('/avatar-default.svg')}));
  check('first bubble visible without scrolling',await page.locator('.bubble').first().evaluate(e=>e.getBoundingClientRect().bottom<innerHeight-90));
  const css=await page.locator('.bubble').first().evaluate(e=>{const s=getComputedStyle(e);return {top:parseFloat(s.paddingTop),side:parseFloat(s.paddingLeft),ratio:parseFloat(s.lineHeight)/parseFloat(s.fontSize)}});
  check('compact padding and line height',css.top>=8&&css.top<=10&&css.side>=12&&css.side<=14&&css.ratio>=1.4&&css.ratio<=1.5);
  await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});
  icon='/icon.svg';await open();check('configured same-origin image loads',await page.locator('.chat-avatar').first().evaluate(async e=>{await e.decode();return e.src.endsWith('/icon.svg')&&e.naturalWidth>0}));
  icon='/missing-avatar.png';await open();await page.waitForFunction(()=>document.querySelector('.chat-avatar')?.src.endsWith('/avatar-default.svg'));check('broken image falls back',await page.locator('.chat-avatar').first().evaluate(e=>e.complete&&e.naturalWidth>0));
  icon=null;long=true;
  for(const width of [320,390,1280]){
    await page.setViewportSize({width,height:900});await open();
    check(`long text stays within ${width}px layout`,await noOverflow());
    await page.locator('.correction-details summary').click();check(`long expanded reason stays within ${width}px layout`,await noOverflow());
    await page.locator('.correct-button').last().scrollIntoViewIfNeeded();
    const safe=await page.locator('.correct-button').last().evaluate(e=>{const r=e.getBoundingClientRect(),nav=document.querySelector('.bottom-nav').getBoundingClientRect();const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return r.bottom<=nav.top&&e.contains(hit)&&r.height>=16&&r.height<=22});
    check(`last correction button clears navigation at ${width}px`,safe);
    if(width===1280)check('desktop chat capped at 680px',await page.locator('.chat').evaluate(e=>e.getBoundingClientRect().width<=680));
    await page.screenshot({path:path.join(out,`long-${width}.png`),fullPage:true});
  }
  long=false;consecutive=true;await open();check('consecutive speaker uses tighter gap',await page.locator('.turn.consecutive').first().evaluate(e=>getComputedStyle(e).marginTop==='-6px'&&!e.querySelector('.speaker')));
  check('no browser runtime errors',errors.length===0);
  await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}catch(error){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});throw error}finally{await browser.close()}
