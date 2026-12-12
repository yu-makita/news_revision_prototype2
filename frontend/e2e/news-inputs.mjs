// Local synthetic demo only. Axis flags are browser response fixtures; the Python API is unchanged.
import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
const base=process.env.PWA_BASE_URL||'http://localhost:8000';
if(!['localhost','127.0.0.1','[::1]'].includes(new URL(base).hostname))throw new Error('Local demo only');
const out=path.resolve(import.meta.dirname,'../../.local_transfer/news_input_screens');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,...(process.env.PWA_CHROME_EXECUTABLE?{executablePath:process.env.PWA_CHROME_EXECUTABLE}:{})});
const context=await browser.newContext({viewport:{width:1280,height:1000},serviceWorkers:'block'});const page=await context.newPage();page.setDefaultTimeout(20000);
let axis=false;const checks=[],errors=[],writes=[];
page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(r.method()==='POST'&&/\/api\/news\//.test(r.url()))writes.push({url:r.url(),body:r.postDataJSON()})});
await page.route('**/api/news/flows/**',async route=>{
  const response=await route.fetch(),data=await response.json();
  if(axis&&data.candidates)Object.assign(data.candidates,{generation_version:'axis_v2',is_fallback:false,left_label:'費用を重視',right_label:'使いやすさを重視',axis_positions:[1,2,3,4,5,6,7],opinion_ids:Array.from({length:10},(_,i)=>String(i+1)),self_check:{natural_axis:true,ordered:true,distinct:true}});
  if(!axis&&data.candidates)Object.assign(data.candidates,{is_fallback:true,left_label:'',right_label:'',axis_positions:[]});
  await route.fulfill({response,json:data});
});
function check(name,value){if(!value)throw new Error(name);checks.push(name)}
async function shot(name){await page.screenshot({path:path.join(out,name+'.png'),fullPage:true})}
const next=()=>page.getByRole('button',{name:'確認・訂正へ進む',exact:true});
const save=()=>page.getByRole('button',{name:'この内容で確定して保存する',exact:true});
async function columns(selector){return page.locator(selector).evaluate(e=>getComputedStyle(e).gridTemplateColumns.split(' ').length)}
async function generate(){await page.locator('.news-article-grid .news-preview-button').first().click();await page.getByRole('button',{name:'この記事で進む',exact:true}).click();await page.getByRole('button',{name:'分身AIの意見を生成する',exact:true}).click();await page.locator('.news-choices').waitFor()}
async function back(){await page.getByRole('button',{name:'← 意見選択に戻る',exact:true}).click();await page.locator('.news-choices').waitFor()}
async function newRecommendation(){if(await page.getByRole('button',{name:'ニュースのトップに戻る',exact:true}).count()){await page.getByRole('button',{name:'ニュースのトップに戻る',exact:true}).click();await page.locator('.news-article-grid').waitFor();return}if(!await page.locator('.news-start').evaluate(e=>e.open))await page.locator('.news-start summary').click();await page.getByRole('button',{name:'新しい推薦を始める',exact:true}).click()}
try{
  const config=await(await page.request.get(base+'/api/config')).json();if(!config.demo)throw new Error('Synthetic demo API required');
  await page.goto(base);await page.getByLabel('参加者ID',{exact:true}).fill('P9001');await page.getByRole('button',{name:'ログイン',exact:true}).click();await page.getByRole('navigation',{name:'メインナビゲーション'}).getByRole('button',{name:'ニュース',exact:true}).click();await page.getByRole('button',{name:'ニュースを取得・推薦する',exact:true}).click();await page.locator('.news-article-grid .news-choice').nth(8).waitFor();
  check('desktop nine articles use three columns',await columns('.news-article-grid')===3&&await page.locator('.news-article-grid .news-choice').count()===9);
  const selections=writes.filter(r=>r.url.endsWith('/select')).length;await page.locator('.news-article-grid .news-preview-button').first().click();check('article preview does not save selection',writes.filter(r=>r.url.endsWith('/select')).length===selections);await shot('article-grid-desktop');
  await page.getByRole('button',{name:'この記事で進む',exact:true}).click();await page.getByRole('button',{name:'分身AIの意見を生成する',exact:true}).click();await page.locator('.news-choices').waitFor();
  check('independent opinions have 3 by 3 plus separate tenth',await columns('.news-choice-grid')===3&&await page.locator('.news-choice-grid .news-choice').count()===9&&await page.locator('.news-tenth .news-choice').count()===1);
  check('independent opinions have no numeric slider',await page.getByRole('slider').count()===0);await page.getByRole('button',{name:'意見 10 を開く',exact:true}).click();check('candidate preview is not selection',await next().isDisabled());await page.getByRole('button',{name:'この意見を選ぶ',exact:true}).click();check('tenth candidate is selected by explicit action',(await page.locator('.news-selection').innerText()).includes('意見 10 を選択中'));
  await page.getByRole('button',{name:'該当する意見がない',exact:true}).click();check('none requires participant text',await next().isDisabled());await page.getByLabel('意見への訂正・補足',{exact:true}).fill('家族の通院で使える時間を大切にしたいです。');await next().click();await page.locator('.news-final-opinion').waitFor();
  check('review uses separate page and initial unchanged choice',await page.locator('.news-choices').isHidden()&&await page.getByRole('radio',{name:'このままでよい',exact:true}).isChecked()&&await page.getByLabel('確定する本人の意見',{exact:true}).count()===0);
  check('ratings and reason have no initial answer',await page.locator('.news-rating-options input:checked').count()===0&&await page.locator('.news-reason input:checked').count()===0&&await save().isDisabled());
  await page.getByRole('radio',{name:'判断できない',exact:true}).check();check('reason and extra value stay optional',await save().isEnabled()&&await page.getByRole('checkbox').count()===0);
  await page.getByRole('radio',{name:'修正する',exact:true}).check();const final='通院の日には、費用だけでなく待ち時間も確かめたいです。';await page.getByLabel('確定する本人の意見',{exact:true}).fill(final);await back();await next().click();check('back navigation preserves opinion edits and ratings',await page.locator('.news-final-opinion').innerText()===final&&await page.getByRole('radio',{name:'判断できない',exact:true}).isChecked());await save().click();await page.getByRole('heading',{name:'あなたの意見を保存しました',exact:true}).waitFor();
  const saved=writes.filter(r=>r.url.endsWith('/save')).at(-1).body;check('optional blanks and exact rating reach unchanged API',saved.reason===''&&saved.category===null&&saved.user_added===''&&saved.final_opinion===final&&saved.ratings[0].rating==='判断できない');
  await page.reload();await page.getByRole('navigation',{name:'メインナビゲーション'}).getByRole('button',{name:'ニュース',exact:true}).click();await page.getByRole('button',{name:'ニュース履歴',exact:true}).click();await page.getByRole('button',{name:/保存した推薦を開く/}).last().click();await page.locator('.news-final-opinion').waitFor();check('history resumes saved opinion and exact rating',await page.locator('.news-final-opinion').innerText()===final&&(await(await page.request.get(writes.filter(r=>r.url.endsWith('/save')).at(-1).url.replace(/\/save$/,''))).json()).confirmed_input.feedback_items[0].user_rating==='判断できない');
  axis=true;await newRecommendation();await generate();const slider=page.getByRole('slider',{name:'意見の位置',exact:true});await slider.waitFor();check('axis starts at four while unanswered',await slider.inputValue()==='4'&&await next().isDisabled());
  for(const value of [1,4,7]){
    const previousChoice=await page.locator('.news-selection').innerText(),reviewCount=writes.filter(r=>r.url.endsWith('/review')).length;
    await slider.focus();await slider.press('Home');for(let n=1;n<value;n++)await slider.press('ArrowRight');check(`browsing position ${value} does not confirm selection`,writes.filter(r=>r.url.endsWith('/review')).length===reviewCount&&await page.locator('.news-selection').innerText().then(t=>t.split('（')[0]===previousChoice.split('（')[0]));
    await page.getByRole('button',{name:'この意見を選ぶ',exact:true}).click();await slider.press(value===1?'End':'Home');check(`moving slider preserves selected ID ${value}`,(await page.locator('.news-selection').innerText()).includes(`意見 ${value} を選択中`));await next().click();await page.locator('.news-final-opinion').waitFor();check(`slider ${value} maps to original opinion ID`,writes.filter(r=>r.url.endsWith('/review')).at(-1).body.selected_id===String(value));await back();
  }
  await page.locator('.news-alternatives summary').click();await page.getByRole('button',{name:/意見 10 · 視点10/}).click();await next().click();await page.locator('.news-final-opinion').waitFor();check('alternative ten keeps its independent ID',writes.filter(r=>r.url.endsWith('/review')).at(-1).body.selected_id==='10');
  await page.getByRole('radio',{name:'違う',exact:true}).check();check('disagree requires correction',await save().isDisabled());await page.getByLabel('仮説1への訂正',{exact:true}).fill('通院するときには時間を重視します。');check('disagree correction enables save',await save().isEnabled());await page.getByRole('radio',{name:'一部合っている',exact:true}).check();await page.getByLabel('仮説1への訂正',{exact:true}).fill('');check('partly agree also requires correction',await save().isDisabled());await page.getByRole('radio',{name:'合っている',exact:true}).check();check('agree needs no correction and is not numeric',await save().isEnabled()&&await page.getByRole('radio',{name:'合っている',exact:true}).inputValue()==='合っている');
  await page.getByRole('radio',{name:'状況によって判断が変わる',exact:true}).check();await page.getByLabel('本人の訂正理由・補足',{exact:true}).fill('通院の日に限るからです。');await shot('review-desktop');
  await page.setViewportSize({width:390,height:844});await shot('review-mobile');check('mobile review does not overflow',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await save().click();await page.getByRole('heading',{name:'あなたの意見を保存しました',exact:true}).waitFor();const last=writes.filter(r=>r.url.endsWith('/save')).at(-1).body;check('reason radio and agreement persist original strings',last.category==='状況によって判断が変わる'&&last.ratings[0].rating==='合っている'&&last.ratings[0].correction==='');
  axis=false;
  for(const rating of ['一部合っている','違う']){
    await newRecommendation();await generate();await page.getByRole('button',{name:'意見 1 を開く',exact:true}).click();await page.getByRole('button',{name:'この意見を選ぶ',exact:true}).click();await next().click();await page.getByRole('radio',{name:rating,exact:true}).check();await page.getByLabel('仮説1への訂正',{exact:true}).fill('通院のときの条件を優先します。');await save().click();await page.getByRole('heading',{name:'あなたの意見を保存しました',exact:true}).waitFor();
    const request=writes.filter(r=>r.url.endsWith('/save')).at(-1),stored=await(await page.request.get(request.url.replace(/\/save$/,''))).json();
    check(`${rating} stores exact rating and required correction`,request.body.ratings[0].rating===rating&&stored.confirmed_input.feedback_items[0].user_rating===rating&&stored.confirmed_input.feedback_items[0].user_correction==='通院のときの条件を優先します。');
  }
  axis=false;await newRecommendation();await generate();check('mobile grid adjusts to two columns',await columns('.news-choice-grid')===2);await shot('opinion-grid-mobile');await page.setViewportSize({width:320,height:844});check('narrow grid adjusts to one column without overflow',await columns('.news-choice-grid')===1&&await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  check('no browser runtime errors',errors.length===0);await fs.writeFile(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,synthetic_only:true},null,2));console.log(JSON.stringify({passed:checks.length,checks}));
}catch(error){await shot('failure');throw error}finally{await browser.close()}
