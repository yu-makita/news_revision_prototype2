import fs from 'node:fs/promises';
import path from 'node:path';
const root=path.resolve(import.meta.dirname,'../dist');
const forbidden=['CANARY_FRONTEND_SECRET','PGPASSWORD','SUPABASE_DB_CA_CERT','GEMINI_API_KEY','GROQ_API_KEY'];
async function scan(directory){
  for(const entry of await fs.readdir(directory,{withFileTypes:true})){
    const file=path.join(directory,entry.name);
    if(entry.isDirectory())await scan(file);
    else{
      if(file.endsWith('.map'))throw new Error('Production sourcemap must not be emitted');
      if(/\.(?:html|js|css|json|webmanifest|svg)$/.test(file)){
        const body=await fs.readFile(file,'utf8');
        if(forbidden.some(value=>body.includes(value)))throw new Error('Server credential marker detected in browser build');
      }
    }
  }
}
await scan(root);
const manifest=JSON.parse(await fs.readFile(path.join(root,'manifest.webmanifest'),'utf8'));
if(manifest.display!=='standalone'||manifest.icons.length<2)throw new Error('Invalid PWA manifest');
console.log('Browser credential-marker and PWA manifest checks passed.');

const html=await fs.readFile(path.join(root,'index.html'),'utf8');
if(manifest.name!=='ShovelMe'||manifest.short_name!=='ShovelMe'||!manifest.description.includes('しゃべルミー'))throw new Error('Invalid ShovelMe installation branding');
if(!html.includes('<title>ShovelMe</title>')||!html.includes('name="apple-mobile-web-app-title" content="ShovelMe"'))throw new Error('Invalid ShovelMe browser/home-screen title');
if(manifest.start_url!=='/'||manifest.scope!=='/'||manifest.icons.some(icon=>!icon.src.startsWith('/')))throw new Error('PWA must remain origin-relative');
const sw=await fs.readFile(path.join(root,'sw.js'),'utf8');
if(!sw.includes('NetworkOnly')||!sw.includes('/api/'))throw new Error('API must remain outside offline cache');
console.log('ShovelMe title, installation name and service worker checks passed.');
