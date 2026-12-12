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
