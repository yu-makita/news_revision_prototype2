// Ephemeral local PostgreSQL only. No production DSN, data file or environment is read.
import {PGlite} from '@electric-sql/pglite';
import {PGLiteSocketServer} from '@electric-sql/pglite-socket';
import {vector} from '@electric-sql/pglite-pgvector';
import fs from 'node:fs/promises';
import path from 'node:path';
import {spawn} from 'node:child_process';
const root=path.resolve(import.meta.dirname,'../..');
let db,server;
try {
  db=await PGlite.create({extensions:{vector}});
  await db.exec(`CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN;
    CREATE SCHEMA auth; CREATE TABLE auth.users(id uuid PRIMARY KEY);
    CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT NULL::uuid $$;
    CREATE TABLE public.avatar_test_marker(marker text); INSERT INTO public.avatar_test_marker VALUES('avatar_synthetic_only');`);
  await db.exec(await fs.readFile(path.join(root,'migration_tools/001_supabase_schema.sql'),'utf8'));
  await db.exec(await fs.readFile(path.join(root,'migration_tools/002_pgvector.sql'),'utf8'));
  await db.exec(`INSERT INTO private.migration_batches(batch_id,manifest_json,manifest_hash,report_json)
      VALUES('00000000-0000-4000-8000-000000000001','{}','synthetic','{}');
    INSERT INTO private.migration_raw_rows(raw_row_id,batch_id,sheet_name,row_number,headers_json,cells_json,row_hash)
      SELECT ('00000000-0000-4000-8000-'||lpad(i::text,12,'0'))::uuid,'00000000-0000-4000-8000-000000000001','users',i,'[]','[]','synthetic' FROM generate_series(1,17) i;
    INSERT INTO app.participants(user_id,raw_row_id,import_batch_id,source_ordinal)
      SELECT 'SYNTHETIC-'||i,('00000000-0000-4000-8000-'||lpad(i::text,12,'0'))::uuid,'00000000-0000-4000-8000-000000000001',i FROM generate_series(1,17) i;`);
  await db.exec(await fs.readFile(path.join(root,'migration_tools/004_speech_style_profiles.sql'),'utf8'));
  await db.exec(await fs.readFile(path.join(root,'migration_tools/005_participant_credentials.sql'),'utf8'));
  await db.exec(await fs.readFile(path.join(root,'migration_tools/006_basic_profiles.sql'),'utf8'));
  for(const file of ['003_correction_jobs.sql','007_experiment_evaluations.sql','009_experiment_automatic_progress.sql','010_experiment_evaluation_only.sql','011_completed_mode_usage.sql','012_experiment_dialogue_imports.sql']){
    await db.exec(await fs.readFile(path.join(root,'migration_tools',file),'utf8'));
  }
  const ddl=await fs.readFile(path.join(root,'migration_tools/014_my_avatar.sql'),'utf8');
  await db.exec(ddl);await db.exec(ddl);
  const ragDdl=await fs.readFile(path.join(root,'migration_tools/015_avatar_pgvector_search.sql'),'utf8');
  await db.exec(ragDdl);await db.exec(ragDdl);
  const pwaDdl=await fs.readFile(path.join(root,'migration_tools/016_avatar_pwa.sql'),'utf8');
  await db.exec(pwaDdl);await db.exec(pwaDdl);
  const newsDdl=await fs.readFile(path.join(root,'migration_tools/017_news_api_flows.sql'),'utf8');
  await db.exec(newsDdl);
  await db.exec(await fs.readFile(path.join(root,'migration_tools/018_avatar_learning_workspace.sql'),'utf8')); await db.exec(newsDdl);
  await db.exec(await fs.readFile(path.join(root,'migration_tools/018_avatar_learning_workspace.sql'),'utf8'));
  await db.exec(await fs.readFile(path.join(root,'migration_tools/019_onishi_cork_tacit.sql'),'utf8'));
  await db.exec(await fs.readFile(path.join(root,'migration_tools/019_onishi_cork_tacit.sql'),'utf8'));
  await db.exec(await fs.readFile(path.join(root,'migration_tools/020_onishi_admin_knowledge.sql'),'utf8'));
  await db.exec(await fs.readFile(path.join(root,'migration_tools/020_onishi_admin_knowledge.sql'),'utf8'));
  server=new PGLiteSocketServer({db,host:'127.0.0.1',port:55438,inspect:false,debug:false,maxConnections:4});
  await server.start();
  const python=process.env.AVATAR_TEST_PYTHON;
  if(!python)throw new Error('AVATAR_TEST_PYTHON required');
  const code=process.env.AVATAR_REFRESH_TESTS==='1'
    ? "import sys;sys.path.insert(0,'.local_transfer/avatar_test_deps');from migration_tools.integration.refresh_tests import main;main()"
    : "import sys;sys.path.insert(0,'.local_transfer/avatar_test_deps');from migration_tools.integration.avatar_tests import main;main()";
  const child=spawn(python,['-X','utf8','-c',code],{cwd:root,windowsHide:true,env:{...process.env,AVATAR_LOCAL_TEST:'synthetic',PERFORMANCE_LOG_ENABLED:'0'},stdio:['ignore','pipe','pipe']});
  let output='';child.stdout.on('data',b=>output+=b);child.stderr.on('data',b=>output+=b);
  const exit=await new Promise((resolve,reject)=>{child.on('close',resolve);child.on('error',reject)});
  await fs.writeFile(path.join(root,'.local_transfer/avatar_sql_tests.txt'),output);
  console.log(output);process.exitCode=exit;
  const count=(await db.query('SELECT count(*)::int n FROM app.participants')).rows[0].n;
  if(count!==17)throw new Error('Synthetic source data changed');
}catch(e){console.error(JSON.stringify({failed:true,code:e.code||'LOCAL_TEST_ERROR'}));process.exitCode=1;}
finally{if(server)await server.stop();if(db)await db.close();}
