"""実DB・APIを使用しない参加者移行の検証。"""
import copy
import json
import os
import unittest
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch
from migration_tools import participant_transfer as m

# SQLの構成を値なしで検査する関数
def sql_text(query):
    return query if isinstance(query,str) else query.as_string(None)

# 部分保存・ロールバックを検証する隔離メモリ接続を表すクラス
class MemoryConnection:
    # 空の移行先と実行記録を用意する関数
    def __init__(self):
        self.data={t:[] for t in m.TABLES}
        self.data["rag.pgvector_backend"]=[dict(singleton=True,active_batch=None,active_profile_id=None,activated_at=None)]
        self.commands=[];self.commits=0;self.rollbacks=0;self.fail_table=None
    # 成功時だけメモリの変更を確定する関数
    @contextmanager
    def transaction(self):
        before=copy.deepcopy(self.data)
        try:yield self
        except Exception:
            self.data=before;self.rollbacks+=1;raise
        else:self.commits+=1
    # INSERT・件数・存在確認を模倣する関数
    def execute(self,query,args=()):
        text=sql_text(query);self.commands.append(text)
        result=Mock()
        if text.startswith("INSERT INTO"):
            table=next(t for t in m.TABLES if m.identifier(t).as_string(None) in text)
            if table==self.fail_table:raise RuntimeError("mock insert failed")
            payload=json.loads(args[0])
            self.data[table].extend(payload if isinstance(payload,list) else [payload])
        elif text.startswith("DELETE FROM"):
            self.data["rag.pgvector_backend"]=[]
        elif " UNION ALL " in text:
            result.fetchall.return_value=[(table,bool(self.data[table])) for table in m.TABLES if table!="rag.pgvector_backend"]
        elif text.startswith("SELECT EXISTS") or text.startswith("SELECT count"):
            table=next(t for t in m.TABLES if m.identifier(t).as_string(None) in text)
            result.fetchone.return_value=(bool(self.data[table]) if text.startswith("SELECT EXISTS") else len(self.data[table]),)
        return result

class TransferTests(unittest.TestCase):
    # 外部キー付きの小規模なスキーマと行を作る関数
    def setUp(self):
        import tempfile
        from pathlib import Path
        from migration_tools import transfer_local
        import connection_guard
        self.config_temp=tempfile.TemporaryDirectory(dir=Path(m.__file__).parent.parent,prefix=".isolated-transfer-")
        self.addCleanup(self.config_temp.cleanup)
        config_root=Path(self.config_temp.name)
        (config_root/".gitignore").write_text("/.local_transfer/\n")
        for module in (transfer_local,connection_guard):
            context=patch.object(module,"ROOT",config_root);context.start();self.addCleanup(context.stop)
        self.schema={t:dict(columns=[],pk=["id"],fks=[]) for t in m.TABLES}
        self.schema["app.participants"].update(pk=["user_id"],fks=[("private.migration_raw_rows",["raw_row_id"],["raw_row_id"])])
        self.schema["private.migration_raw_rows"].update(pk=["raw_row_id"],fks=[("private.migration_batches",["batch_id"],["batch_id"])])
        self.schema["private.migration_batches"]["pk"]=["batch_id"]
        self.schema["rag.pgvector_backend"]["pk"]=["singleton"]
        self.schema["rag.pgvector_versions"].update(pk=["version_id"],fks=[("rag.pgvector_versions",["parent_version_id"],["version_id"])])
        self.schema["rag.pgvector_heads"].update(pk=["id"],fks=[("rag.pgvector_versions",["current_version_id"],["version_id"])])
        self.schema["app.participants"]["view_definitions"]={}
        validation=patch("migration_tools.transfer_schema.validate_data",return_value=[])
        validation.start();self.addCleanup(validation.stop)
        self.source={t:[] for t in m.TABLES}
        self.source["app.participants"]=[dict(user_id="P0001",raw_row_id="raw1"),dict(user_id="P0002",raw_row_id="raw2")]
        self.source["private.migration_raw_rows"]=[dict(raw_row_id="raw1",batch_id="b1",headers_json='["user_id"]',cells_json='[{"userEnteredValue":{"stringValue":"P0001"}}]'),dict(raw_row_id="raw2",batch_id="b1",headers_json='["user_id"]',cells_json='[{"userEnteredValue":{"stringValue":"P0002"}}]')]
        self.source["private.migration_batches"]=[dict(batch_id="b1",manifest_hash="original-hash",manifest_json="OTHER PARTICIPANT",report_json="PRIVATE")]
        self.source["rag.pgvector_backend"]=[dict(singleton=True,active_batch=None,active_profile_id=None,activated_at=None)]
        self.source["rag.pgvector_versions"]=[dict(user_id="P0001",version_id="v2",parent_version_id="v1",embedding="[0.1,0.2]"),dict(user_id="P0001",version_id="v1",parent_version_id=None,embedding="[0.1,0.2]")]
        self.source["rag.pgvector_heads"]=[dict(id="h1",user_id="P0001",current_version_id="v2")]
        for table,meta in self.schema.items():
            keys=sorted(set(meta["pk"])|{k for row in self.source[table] for k in row})
            meta["columns"]=[[key,"text",False,False,False] for key in keys]
    # WHERE条件だけを評価するメモリ上の読取を行う関数
    def read(self,conn,table,where,args,limit):
        data=conn.data if isinstance(conn,MemoryConnection) else self.source
        text=sql_text(where)
        if text=="true":return copy.deepcopy(data[table])
        if "ANY" in text:
            key="news_id" if "news_id" in text else "user_id"
            return copy.deepcopy([r for r in data[table] if r.get(key) in args[0]])
        import re
        clauses=text.split(" OR ");offset=0;conditions=[]
        for clause in clauses:
            keys=re.findall(r'"([a-z_]+)" = %s',clause)
            conditions.append(list(zip(keys,args[offset:offset+len(keys)])));offset+=len(keys)
        return copy.deepcopy([r for r in data[table] if any(all(r.get(k)==v for k,v in condition) for condition in conditions)])
    # 明示IDと大文字正規化を確認する関数
    def test_explicit_scope(self):
        self.assertEqual(m.participants([" p0001 ","P0001"]),["P0001"])
        for ids in ([],[""],["*"]):
            with self.assertRaises(m.TransferError):m.participants(ids)
    # 所有者・原本・版管理の範囲と順序を検証する関数
    def test_dependency_closure_order_and_privacy(self):
        with patch.object(m,"read_rows",side_effect=self.read):rows=m.collect(None,["P0001"],self.schema)
        text=json.dumps(rows)
        self.assertNotIn("P0002",text);self.assertNotIn("raw2",text);self.assertNotIn("OTHER PARTICIPANT",text)
        versions=[r["version_id"] for t,r in rows if t=="rag.pgvector_versions"]
        self.assertEqual(versions,["v1","v2"])
        self.assertLess(next(i for i,(t,r) in enumerate(rows) if t=="private.migration_raw_rows"),next(i for i,(t,r) in enumerate(rows) if t=="app.participants"))
        self.assertIn('[0.1,0.2]',text)
    # 除外テーブルへのFKを黙って切り捨てない関数
    def test_excluded_dependency_blocks(self):
        self.schema["app.participants"]["fks"]=[("experiment.evaluations",["raw_row_id"],["id"])]
        with patch.object(m,"read_rows",side_effect=self.read),self.assertRaisesRegex(m.TransferError,"excluded_foreign_key_dependency"):
            m.collect(None,["P0001"],self.schema)
    # 未指定参加者や過大なデータを拒否する関数
    def test_missing_participant_and_row_cap(self):
        with patch.object(m,"read_rows",side_effect=self.read):
            with self.assertRaisesRegex(m.TransferError,"participant_not_found"):m.collect(None,["P9999"],self.schema)
            with self.assertRaisesRegex(m.TransferError,"row_limit"):m.collect(None,["P0001"],self.schema,limit=1)
    # dry-runが新DBへ書き込まないことを確認する関数
    def test_dry_run_no_writes(self):
        conn=MemoryConnection()
        with patch("connection_guard.verify_environment") as verify,patch.object(m,"catalog",return_value=self.schema),patch.object(m,"read_rows",side_effect=self.read):
            m.apply_rows(conn,[],self.schema,["P0001"],{},100,dry_run=True)
            verify.assert_called_once_with(conn)
        self.assertFalse(any(c.startswith(("INSERT","DELETE","UPDATE","LOCK")) for c in conn.commands))
        self.assertEqual(conn.commands[0],"SET TRANSACTION READ ONLY")
    # 移行全行・head・検索集合の照合と再実行の拒否を確認する関数
    def test_apply_verified_and_nonempty_rejected(self):
        conn=MemoryConnection()
        with patch.object(m,"read_rows",side_effect=self.read):rows=m.collect(None,["P0001"],self.schema)
        with patch("connection_guard.verify_environment"),patch.object(m,"catalog",return_value=self.schema),patch.object(m,"read_rows",side_effect=self.read),patch.object(m,"view_fingerprints",return_value={"mock":"same"}):
            m.apply_rows(conn,rows,self.schema,["P0001"],{"mock":"same"},100,dry_run=False)
            self.assertEqual(conn.commits,2)
            with self.assertRaisesRegex(m.TransferError,"destination_not_empty"):m.apply_rows(conn,rows,self.schema,["P0001"],{},100,dry_run=False)
        self.assertEqual(conn.data["app.participants"][0]["user_id"],"P0001")
    # 途中の挿入失敗が全体を戻すことを検証する関数
    def test_insert_failure_rolls_back(self):
        conn=MemoryConnection();before=copy.deepcopy(conn.data);conn.fail_table="rag.pgvector_versions"
        with patch.object(m,"read_rows",side_effect=self.read):rows=m.collect(None,["P0001"],self.schema)
        with patch("connection_guard.verify_environment"),patch.object(m,"catalog",return_value=self.schema),patch.object(m,"read_rows",side_effect=self.read):
            with self.assertRaises(RuntimeError):m.apply_rows(conn,rows,self.schema,["P0001"],{},100,dry_run=False)
        self.assertEqual(conn.data,before);self.assertEqual(conn.rollbacks,1)
    # 照合不一致でもコミットしないことを検証する関数
    def test_view_mismatch_rolls_back(self):
        conn=MemoryConnection();before=copy.deepcopy(conn.data)
        with patch.object(m,"read_rows",side_effect=self.read):rows=m.collect(None,["P0001"],self.schema)
        with patch("connection_guard.verify_environment"),patch.object(m,"catalog",return_value=self.schema),patch.object(m,"read_rows",side_effect=self.read),patch.object(m,"view_fingerprints",return_value={"wrong":1}):
            with self.assertRaisesRegex(m.TransferError,"head_or_searchable"):m.apply_rows(conn,rows,self.schema,["P0001"],{},100,dry_run=False)
        self.assertEqual(conn.data,before)
    # 環境照合失敗ならトランザクションすら開始しない関数
    def test_identity_failure_before_write(self):
        conn=MemoryConnection()
        with patch("connection_guard.verify_environment",side_effect=RuntimeError("mock")):
            with self.assertRaises(RuntimeError):m.apply_rows(conn,[],self.schema,[],{},100,dry_run=False)
        self.assertEqual(conn.commands,[])
    # 旧接続情報が新DB通常設定へ混ざらないことを検証する関数
    def test_source_settings_and_project_separation(self):
        ref="s"*20
        values={"PROJECT_NAME":"news_revision_prototype1","PROJECT_REF":ref,"ALLOWED_HOST":"db."+ref+".supabase.co","PGHOST":"db."+ref+".supabase.co","PGPORT":"5432","PGDATABASE":"postgres","PGUSER":m.SOURCE_READER_ROLE,"PGPASSWORD":"MOCK_SECRET","PGSSLROOTCERT":"mock.crt","PGSSLMODE":"verify-full"}
        env={"MIGRATION_SOURCE_"+k:v for k,v in values.items()}
        with patch.dict(os.environ,env,clear=True),patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":"t"*20}):
            settings=m.source_settings();self.assertIn("default_transaction_read_only=on",settings["options"]);self.assertIn("row_security=off",settings["options"])
        with patch.dict(os.environ,env,clear=True),patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":ref}),self.assertRaisesRegex(m.TransferError,"source_project_must_differ"):m.source_settings()
    # 旧接続へのDSN混入・誤ホスト・TLS無効化を拒否する関数
    def test_source_rejects_unsafe_settings(self):
        ref="s"*20
        base=dict(PROJECT_NAME="news_revision_prototype1",PROJECT_REF=ref,ALLOWED_HOST="db."+ref+".supabase.co",PGHOST="db."+ref+".supabase.co",PGPORT="5432",PGDATABASE="postgres",PGUSER=m.SOURCE_READER_ROLE,PGPASSWORD="MOCK_SECRET",PGSSLROOTCERT="mock.crt",PGSSLMODE="verify-full")
        for field,value in (("DSN","postgresql://MOCK_SECRET"),("PGHOST","old.invalid"),("PGSSLMODE","disable"),("PGPASSWORD","")):
            env={"MIGRATION_SOURCE_"+k:v for k,v in dict(base,**{field:value}).items()}
            with self.subTest(field=field),patch.dict(os.environ,env,clear=True),patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":"t"*20}):
                with self.assertRaises(m.TransferError) as error:m.source_settings()
                self.assertNotIn("MOCK_SECRET",str(error.exception))

    # 読取専用にならない旧接続を返さず閉じる関数
    def test_source_readonly_failure_closes(self):
        conn=Mock();conn.transaction.return_value=nullcontext();conn.execute.return_value.fetchone.return_value=("off",)
        with patch.object(m,"source_settings",return_value={}),patch("psycopg.connect",return_value=conn),self.assertRaisesRegex(m.TransferError,"source_not_readonly"):
            with m.source_snapshot():self.fail("must not yield")
        conn.close.assert_called_once()

    # 旧DBへ送る命令がSELECTとSETだけであることを確認する関数
    def test_source_snapshot_readonly(self):
        conn=Mock();conn.transaction.return_value=nullcontext();conn.execute.return_value.fetchone.return_value=("on",)
        with patch.object(m,"source_settings",return_value={}),patch.object(m,"validate_source_role"),patch("psycopg.connect",return_value=conn):
            with m.source_snapshot() as actual:self.assertIs(actual,conn)
        conn.close.assert_called_once()
        self.assertTrue(all(sql_text(c.args[0]).startswith(("SET ","SELECT ")) for c in conn.execute.call_args_list))
    # 移行後照合が読み取り専用で既存データを検証する関数
    def test_verify_only_no_writes(self):
        conn=MemoryConnection()
        with patch.object(m,"read_rows",side_effect=self.read):rows=m.collect(None,["P0001"],self.schema)
        with patch("connection_guard.verify_environment"),patch.object(m,"catalog",return_value=self.schema),patch.object(m,"read_rows",side_effect=self.read),patch.object(m,"view_fingerprints",return_value={}):
            m.apply_rows(conn,rows,self.schema,["P0001"],{},100,dry_run=False)
            conn.commands=[]
            m.apply_rows(conn,rows,self.schema,["P0001"],{},100,dry_run=False,verify_only=True)
        self.assertEqual(conn.commands[0],"SET TRANSACTION READ ONLY")
        self.assertFalse(any(c.startswith(("INSERT","DELETE","UPDATE","LOCK")) for c in conn.commands))

    # 列や外部キー構造が異なれば書込み前に停止する関数
    def test_schema_mismatch(self):
        conn=MemoryConnection()
        with patch("connection_guard.verify_environment"),patch.object(m,"catalog",return_value={}):
            with self.assertRaisesRegex(m.TransferError,"schema_mismatch"):m.apply_rows(conn,[],self.schema,[],{},100,dry_run=False)
        self.assertFalse(any(c.startswith(("INSERT","DELETE")) for c in conn.commands))

    # 参照先の行が見えない場合に欠落を無視しない関数
    def test_missing_dependency(self):
        self.source["private.migration_raw_rows"]=[]
        with patch.object(m,"read_rows",side_effect=self.read),self.assertRaisesRegex(m.TransferError,"missing_or_invisible_dependency"):
            m.collect(None,["P0001"],self.schema)

    # 版管理の循環を検知する関数
    def test_parent_cycle(self):
        self.source["rag.pgvector_versions"][1]["parent_version_id"]="v2"
        with patch.object(m,"read_rows",side_effect=self.read),self.assertRaisesRegex(m.TransferError,"cyclic_dependency"):
            m.collect(None,["P0001"],self.schema)

    # 元のハッシュと削減後のマニフェストを区別する関数
    def test_manifest_hash_and_activation_preserved(self):
        row=dict(batch_id="b",manifest_hash="original",manifest={"private":"name"},verified_report={"all_match":True,"private":"name"},status="active")
        result=m.transform("rag.pinecone_imports",row)
        self.assertEqual(result["manifest"]["original_manifest_hash"],"original")
        self.assertNotEqual(result["manifest_hash"],"original")
        self.assertTrue(result["verified_report"]["all_match"])
        self.assertEqual(result["status"],"active")
        self.assertNotIn("name",json.dumps(result))

    # 承認ダイジェストがない実移行では新DBを開かない関数
    def test_apply_without_confirmation_never_inserts(self):
        from io import StringIO
        with patch.object(m,"source_snapshot",return_value=nullcontext(Mock())),patch.object(m,"catalog",return_value=self.schema),patch.object(m,"collect",return_value=[]),patch.object(m,"view_fingerprints",return_value={}),patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":"mock","PROJECT_ENVIRONMENT_ID":"mock"}),patch.object(m,"connection_settings",return_value={}),patch.object(m,"connect") as connect,patch.object(m,"apply_rows") as apply,patch("sys.stdout",new_callable=StringIO) as output:
            self.assertEqual(m.main(["--participant","p0001","--apply"]),1)
            self.assertTrue(connect.called)
            apply.assert_not_called()
            self.assertIn("plan_confirmation_required",output.getvalue())

    # 原本行の所有者を指定範囲と照合する関数
    def test_raw_owner_outside_scope(self):
        self.source["private.migration_raw_rows"][0]["cells_json"]='[{"userEnteredValue":{"stringValue":"P0002"}}]'
        with patch.object(m,"read_rows",side_effect=self.read),self.assertRaisesRegex(m.TransferError,"raw_row_outside_participant_scope"):
            m.collect(None,["P0001"],self.schema)

    # 同じ選択範囲内でも別人の原本を誤参照していれば停止する関数
    def test_raw_owner_mismatch(self):
        self.source["app.participants"][0]["raw_row_id"]="raw2"
        with patch.object(m,"read_rows",side_effect=self.read),self.assertRaisesRegex(m.TransferError,"raw_row_owner_mismatch"):
            m.collect(None,["P0001","P0002"],self.schema)

    # 所有者不明の原本や壊れた原本をコピーしない関数
    def test_raw_unknown_owner(self):
        for row in ({"headers_json":"[]","cells_json":"[]"},{"headers_json":"bad","cells_json":"[]"}):
            with self.assertRaisesRegex(m.TransferError,"raw_row_owner_not_verifiable"):m.validate_raw_scope(row,["P0001"])

    # 公開ニュース原本の固定列だけは所有者なしで許可する関数
    def test_public_news_raw(self):
        from migration_tools.schema import COLUMNS
        self.assertIsNone(m.validate_raw_scope({"headers_json":json.dumps(COLUMNS["daily_news"]),"cells_json":"[]"},["P0001"]))

    # ロック待ち上限がロック取得より先に設定されることを確認する関数
    def test_timeout_before_lock(self):
        conn=MemoryConnection()
        with patch("connection_guard.verify_environment"),patch.object(m,"catalog",side_effect=[self.schema,{}]),patch.object(m,"read_rows",side_effect=self.read),self.assertRaises(m.TransferError):
            m.apply_rows(conn,[],self.schema,[],{},100,dry_run=False)
        self.assertLess(next(i for i,c in enumerate(conn.commands) if "lock_timeout" in c),next(i for i,c in enumerate(conn.commands) if c.startswith("LOCK")))

    # ID一覧が本文やプロフィールを取得しないことを確認する関数
    def test_list_ids_only_query(self):
        conn=Mock();conn.execute.return_value.fetchall.return_value=[("P0001",),("P0002",)]
        self.assertEqual(m.list_participants(conn,10),["P0001","P0002"])
        conn.execute.assert_called_once_with("SELECT user_id FROM app.participants ORDER BY user_id LIMIT %s",(11,))

    # 一覧表示では新DB接続や他テーブルの取得をしない関数
    def test_list_cli_no_target_or_payload(self):
        from io import StringIO
        with patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":"mock","PROJECT_ENVIRONMENT_ID":"mock"}),patch.object(m,"source_snapshot",return_value=nullcontext(Mock())),patch.object(m,"list_participants",return_value=["P0001","P0002"]),patch.object(m,"catalog") as catalog,patch.object(m,"connect") as connect,patch("sys.stdout",new_callable=StringIO) as output:
            self.assertEqual(m.main(["--list-participants"]),0)
            report=json.loads(output.getvalue())
        self.assertEqual(report["participant_count"],2);catalog.assert_not_called();connect.assert_not_called()

    # 参加者がいないDBの一覧は0件で返すが全件移行は停止する関数
    def test_empty_list_and_all_scope(self):
        conn=Mock();conn.execute.return_value.fetchall.return_value=[]
        self.assertEqual(m.list_participants(conn,10),[])
        from io import StringIO
        with patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":"mock","PROJECT_ENVIRONMENT_ID":"mock"}),patch.object(m,"source_snapshot",return_value=nullcontext(Mock())),patch.object(m,"list_participants",return_value=[]),patch.object(m,"connect") as connect,patch("sys.stdout",new_callable=StringIO) as output:
            self.assertEqual(m.main(["--all-participants"]),1)
            self.assertIn("no_source_participants",output.getvalue());connect.assert_not_called()

    # 全件dry-runと計画承認の実行経路をモックで確認する関数
    def run_all_cli(self, ids, rows, extra=()):
        from io import StringIO
        with patch.object(m,"source_snapshot",return_value=nullcontext(Mock())),patch.object(m,"list_participants",return_value=ids),patch.object(m,"catalog",return_value=self.schema),patch.object(m,"collect",return_value=rows) as collect,patch.object(m,"view_fingerprints",return_value={}),patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":"mock","PROJECT_ENVIRONMENT_ID":"mock"}),patch.object(m,"connection_settings",return_value={}),patch.object(m,"connect") as connect,patch.object(m,"apply_rows") as apply,patch("sys.stdout",new_callable=StringIO) as output:
            code=m.main(["--all-participants",*extra])
            reports=[json.loads(line) for line in output.getvalue().splitlines()]
            reports=[r for r in reports if "plan_digest" in r or "status" in r]
            calls=apply.call_args
            connected=connect.called
            collected=collect.call_args
        return code,reports,calls,connected,collected

    # 全参加者選択でも書込みが既定にならないことを確認する関数
    def test_all_default_dry_run(self):
        code,reports,calls,connected,collected=self.run_all_cli(["P0001","P0002"],[])
        self.assertEqual(code,0);self.assertEqual(reports[0]["participant_count"],2)
        self.assertEqual(collected.args[1],["P0001","P0002"])
        self.assertTrue(calls.kwargs["dry_run"]);self.assertEqual(reports[-1]["status"],"dry_run_verified")
        self.assertIn("dependencies",reports[0]);self.assertIn("rag_summary",reports[0]);self.assertIn("experiment.*",reports[0]["excluded"])

    # 全参加者の実移行には一致した計画が必要であることを確認する関数
    def test_all_requires_matching_digest(self):
        ids=["P0001"];rows=[("app.participants",{"user_id":"P0001"})]
        digest=self.run_all_cli(ids,rows)[1][0]["plan_digest"]
        code,reports,calls,connected,_=self.run_all_cli(ids,rows,["--apply"])
        self.assertEqual(code,1);self.assertIsNone(calls)
        code,reports,calls,connected,_=self.run_all_cli(ids,rows,["--apply","--confirm-plan",digest])
        self.assertEqual(code,0);self.assertFalse(calls.kwargs["dry_run"])

    # 全参加者集合の増減後に以前の計画を使えないことを確認する関数
    def test_all_participant_set_changed(self):
        digest=self.run_all_cli(["P0001","P0002"],[])[1][0]["plan_digest"]
        for ids in (["P0001"],["P0001","P0002","P0003"]):
            code,reports,calls,connected,_=self.run_all_cli(ids,[],["--apply","--confirm-plan",digest])
            self.assertEqual(code,1);self.assertIsNone(calls)

    # 参加者集合が同じでも内容変更があれば承認を無効にする関数
    def test_all_payload_changed(self):
        rows=[("app.participants",{"user_id":"P0001","display_name":"before"})]
        digest=self.run_all_cli(["P0001"],rows)[1][0]["plan_digest"]
        rows[0][1]["display_name"]="after"
        code,reports,calls,connected,_=self.run_all_cli(["P0001"],rows,["--apply","--confirm-plan",digest])
        self.assertEqual(code,1);self.assertIsNone(calls)

    # スコープの混在と一覧画面からの書込みを禁止する関数
    def test_conflicting_scope_flags(self):
        from io import StringIO
        for args in (["--all-participants","--participant","P0001"],["--list-participants","--apply"],["--list-participants","--verify-only"],[]):
            with patch("sys.stderr",new_callable=StringIO),self.assertRaises(SystemExit):m.main(args)

    # 一覧取得の件数上限を守る関数
    def test_list_limit(self):
        conn=Mock();conn.execute.return_value.fetchall.return_value=[("P0001",),("P0002",)]
        with self.assertRaisesRegex(m.TransferError,"participant_limit_exceeded"):m.list_participants(conn,1)

    # 管理者名は読み取り接続に指定できないことを確認する関数
    def test_source_admin_forbidden(self):
        ref="s"*20
        env={"MIGRATION_SOURCE_"+k:v for k,v in dict(PROJECT_NAME="news_revision_prototype1",PROJECT_REF=ref,ALLOWED_HOST="db."+ref+".supabase.co",PGHOST="db."+ref+".supabase.co",PGPORT="5432",PGDATABASE="postgres",PGUSER="postgres",PGPASSWORD="SECRET",PGSSLROOTCERT="mock.crt",PGSSLMODE="verify-full").items()}
        with patch.dict(os.environ,env,clear=True),patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":"t"*20}),self.assertRaisesRegex(m.TransferError,"source_reader_role_required"):m.source_settings()

    # Session poolerでもstartup optionsに頼らず専用ユーザーを使用する関数
    def test_source_pooler_reader(self):
        ref="s"*20;host="aws-0-ap-northeast-1.pooler.supabase.com"
        env={"MIGRATION_SOURCE_"+k:v for k,v in dict(PROJECT_NAME="news_revision_prototype1",PROJECT_REF=ref,ALLOWED_HOST=host,PGHOST=host,PGPORT="5432",PGDATABASE="postgres",PGUSER=m.SOURCE_READER_ROLE+"."+ref,PGPASSWORD="SECRET",PGSSLROOTCERT="mock.crt",PGSSLMODE="verify-full").items()}
        with patch.dict(os.environ,env,clear=True),patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":"t"*20}):
            settings=m.source_settings();self.assertNotIn("options",settings);self.assertEqual(settings["sslmode"],"verify-full")

    # 専用ロール属性とSELECT限定権限を検証する関数
    def test_reader_role_validation(self):
        conn=Mock()
        def execute(query,args=()):
            result=Mock()
            if "rolname,rolsuper" in query:result.fetchone.return_value=(m.SOURCE_READER_ROLE,False,False,False,False,True)
            elif "has_table_privilege" in query:result.fetchone.return_value=("'SELECT'" in query,)
            else:result.fetchone.return_value=(False,)
            return result
        conn.execute.side_effect=execute
        m.validate_source_role(conn)
        conn.execute.side_effect=None;conn.execute.return_value.fetchone.return_value=("postgres",False,False,False,False,True)
        with self.assertRaisesRegex(m.TransferError,"source_reader_role_attributes_required"):m.validate_source_role(conn)

    # 直接の書込み権限や別ロールへの所属があれば拒否する関数
    def test_reader_write_or_membership_forbidden(self):
        for membership in (True,False):
            conn=Mock();responses=[(m.SOURCE_READER_ROLE,False,False,False,False,True),(membership,),(True,)]
            conn.execute.return_value.fetchone.side_effect=responses
            with self.assertRaisesRegex(m.TransferError,"source_reader_membership_forbidden" if membership else "source_reader_write_privilege_forbidden"):m.validate_source_role(conn)

    # 診断が資格情報を出力しない固定コードであることを確認する関数
    def test_safe_connection_diagnostics(self):
        for text,code in (("password authentication failed for SECRET","source_authentication_failed"),("SSL certificate SECRET failed","source_tls_configuration_error"),("could not translate host name SECRET","source_host_resolution_failed")):
            self.assertEqual(m.source_failure_code(RuntimeError(text)),code)
        error=Mock(sqlstate="28P01")
        self.assertEqual(m.source_failure_code(error),"source_authentication_failed")

    # ロールSQLがCLIの許可対象だけにSELECTを付与することを確認する関数
    def test_reader_sql_grants(self):
        from pathlib import Path
        text=(Path(m.__file__).parent/"source_transfer_reader.sql.example").read_text(encoding="utf-8")
        grant=text.split("GRANT SELECT ON TABLE",1)[1].split("TO prototype2_transfer_reader",1)[0]
        names={x.strip() for x in grant.split(",")}
        self.assertEqual(names,set(m.TABLES+m.VIEWS))
        self.assertNotIn("GRANT ALL",text);self.assertNotIn("GRANT INSERT",text)
        self.assertIn("NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION BYPASSRLS",text)

    # 新DBの失敗を旧DBエラーへ誤分類しない関数
    def test_source_context_preserves_caller_error(self):
        conn=Mock();conn.transaction.return_value=nullcontext();conn.execute.return_value.fetchone.return_value=("on",)
        failure=RuntimeError("target error SECRET")
        with patch.object(m,"source_settings",return_value={}),patch.object(m,"validate_source_role"),patch("psycopg.connect",return_value=conn):
            with self.assertRaises(RuntimeError) as actual:
                with m.source_snapshot():raise failure
            self.assertIs(actual.exception,failure)
        conn.close.assert_called_once()

    # SQLSTATEがなくてもPoolerの認証・ref不一致・制限を判別する関数
    def test_pooler_errors_without_sqlstate(self):
        for message,code in (("FATAL: Tenant or user not found SECRET","source_pooler_project_or_user_not_found"),("FATAL: password authentication failed SECRET","source_authentication_failed"),("MaxClientsInSessionMode SECRET","source_connection_limit_reached"),("connection timed out SECRET","source_connection_timeout"),("connection refused SECRET","source_connection_refused")):
            self.assertEqual(m.source_failure_code(RuntimeError(message)),code)

    # スキーマ差とSQL互換性のエラーを秘密情報なしで判別する関数
    def test_sqlstate_diagnostics(self):
        from psycopg.errors import UndefinedTable,UndefinedColumn,UndefinedFunction,SyntaxError
        for kind,code in ((UndefinedTable,"source_table_or_view_missing"),(UndefinedColumn,"source_column_missing"),(UndefinedFunction,"source_sql_function_incompatible"),(SyntaxError,"source_sql_syntax_error")):
            error=kind("SECRET_COLUMN_OR_PASSWORD")
            detail=m.failure_details(error,"source_catalog")
            self.assertEqual(detail["code"],code);self.assertEqual(detail["sqlstate"],error.sqlstate)
            self.assertNotIn("SECRET_COLUMN_OR_PASSWORD",json.dumps(detail))
        self.assertEqual(m.failure_details(UndefinedTable("secret"),"target_verify_or_transfer")["code"],"target_table_or_view_missing")

    # 旧DBの権限照会は表数に比例せず3回だけにする関数
    def test_reader_checks_batched(self):
        conn=Mock()
        conn.execute.return_value.fetchone.side_effect=[(m.SOURCE_READER_ROLE,False,False,False,False,True),(False,),(False,)]
        m.validate_source_role(conn)
        self.assertEqual(conn.execute.call_count,3)
        self.assertEqual(conn.execute.call_args.args[1],(list(m.TABLES),))

    # 新DBに到達した後の失敗段階をCLIに表示する関数
    def test_main_reports_target_failure_stage(self):
        from io import StringIO
        from psycopg.errors import InvalidPassword
        with patch.object(m,"source_snapshot",return_value=nullcontext(Mock())),patch.object(m,"list_participants",return_value=["P0001"]),patch.object(m,"catalog",return_value=self.schema),patch.object(m,"collect",return_value=[]),patch.object(m,"view_fingerprints",return_value={}),patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":"mock","PROJECT_ENVIRONMENT_ID":"mock"}),patch.object(m,"connection_settings",return_value={}),patch.object(m,"connect",side_effect=InvalidPassword("SECRET")),patch("sys.stdout",new_callable=StringIO) as output:
            self.assertEqual(m.main(["--all-participants"]),1)
            report=json.loads(output.getvalue().splitlines()[-1])
            self.assertEqual(report["stage"],"target_schema_preflight")
            self.assertEqual(report["code"],"target_authentication_failed")
            self.assertNotIn("SECRET",output.getvalue())

    # カタログのchar列をSQLのboolで取得することを検証する関数
    def test_catalog_boolean_flags_and_bytes(self):
        conn=Mock()
        conn.execute.return_value.fetchall.side_effect=[[(t.encode(),b"id",b"text",True,False,False) for t in m.TABLES],[(t.encode(),b"id") for t in m.TABLES],[]]
        actual=m.catalog(conn)
        self.assertEqual(actual[m.TABLES[0]]["columns"],[["id","text",True,False,False]])
        self.assertEqual(conn.execute.call_count,3)
        query=conn.execute.call_args_list[0].args[0]
        self.assertIn("(a.attgenerated <> '') AS is_generated",query)
        self.assertIn("(a.attidentity <> '') AS is_identity",query)
        conn2=Mock()
        conn2.execute.return_value.fetchall.side_effect=[[(t,"id","text",True,False,False) for t in m.TABLES],[(t,"id") for t in m.TABLES],[]]
        self.assertEqual(actual,m.catalog(conn2))

    # 不足表・主キー・自動生成列を別々の原因として示す関数
    def test_catalog_rejection_reason(self):
        for columns,pk,reason in (([],[],"table_missing_or_invisible"),([("id","text",True,False,False)],[],"primary_key_missing"),([("id","text",True,True,False)],[("id",)],"generated_or_identity_column"),([("id","text",True,False,True)],[("id",)],"generated_or_identity_column")):
            conn=Mock();conn.execute.return_value.fetchall.side_effect=[[(m.TABLES[0],*c) for c in columns],[(m.TABLES[0],*k) for k in pk],[]]
            with self.assertRaises(m.TransferError) as error:m.catalog(conn)
            details=m.failure_details(error.exception,"target_verify_or_transfer")
            self.assertEqual(details["reason"],reason)
            self.assertEqual(details["relation"],m.TABLES[0])

    # 001〜012に全対象表・ビュー・PKがあることを静的に確認する関数
    def test_migration_sql_covers_transfer_schema(self):
        from pathlib import Path
        import re
        directory=Path(m.__file__).parent
        ddl="\n".join(p.read_text(encoding="utf-8") for p in sorted(directory.glob("[0-9][0-9][0-9]_*.sql")))
        definitions={name:body for name,body in re.findall(r"CREATE TABLE(?: IF NOT EXISTS)?\s+([a-z_]+\.[a-z_]+)\s*\((.*?)\n\);",ddl,re.S)}
        for table in m.TABLES:
            self.assertIn(table,definitions)
            self.assertIn("PRIMARY KEY",definitions[table])
            self.assertNotRegex(definitions[table],r"GENERATED|IDENTITY")
        views=set(re.findall(r"CREATE VIEW\s+([a-z_]+\.[a-z_]+)",ddl))
        self.assertTrue(set(m.VIEWS)<=views)
        self.assertRegex(ddl,r"ALTER TABLE app.participants\s+ADD COLUMN display_name")

    # 同じ依存表の複数親を1回で取得し再参照しない関数
    def test_dependencies_are_batched_and_reused(self):
        with patch.object(m,"read_rows",side_effect=self.read) as read,patch.object(m,"progress"):
            rows=m.collect(None,["P0001","P0002"],self.schema)
        raw_calls=[c for c in read.call_args_list if c.args[1]=="private.migration_raw_rows"]
        batch_calls=[c for c in read.call_args_list if c.args[1]=="private.migration_batches"]
        self.assertEqual(len(raw_calls),1);self.assertEqual(len(batch_calls),1)
        self.assertEqual(sum(t=="app.participants" for t,r in rows),2)

    # 暗号化パッケージを使うと旧DBを再取得せず同じ計画で移行できる関数
    def test_cached_apply_without_source_reconnect(self):
        import tempfile
        from pathlib import Path
        from io import StringIO
        from migration_tools import transfer_local,transfer_snapshot
        with patch.object(m,"read_rows",side_effect=self.read),patch.object(m,"progress"):
            rows=m.collect(None,["P0001"],self.schema)
        memory={}
        def crypto(value,protect):
            if protect:memory["plain"]=value;return b"encrypted-package"
            self.assertEqual(value,b"encrypted-package");return memory["plain"]
        with tempfile.TemporaryDirectory(dir=transfer_local.ROOT,prefix=".cache-test-") as temp:
            root=Path(temp);(root/".gitignore").write_text("/.local_transfer/\n")
            target=MemoryConnection()
            with patch.object(transfer_local,"ROOT",root),patch.object(transfer_local,"source_configuration",return_value={"PROJECT_REF":"old"}),patch.object(transfer_snapshot,"crypt",side_effect=crypto),patch.object(m,"source_settings",return_value={}),patch.object(m,"validate_project",return_value={"PROJECT_SUPABASE_REF":"new","PROJECT_ENVIRONMENT_ID":"uuid"}),patch.object(m,"source_snapshot",return_value=nullcontext(Mock())) as source,patch.object(m,"list_participants",return_value=["P0001"]),patch.object(m,"catalog",return_value=self.schema),patch.object(m,"collect",return_value=rows),patch.object(m,"view_fingerprints",return_value={}),patch.object(m,"connection_settings",return_value={}),patch.object(m,"connect",side_effect=lambda *args:nullcontext(target)),patch.object(m,"read_rows",side_effect=self.read),patch("connection_guard.verify_environment"),patch("sys.stdout",new_callable=StringIO) as output:
                self.assertEqual(m.main(["--all-participants","--save-snapshot"]),0)
                reports=[json.loads(line) for line in output.getvalue().splitlines()]
                digest=next(r["plan_digest"] for r in reports if "plan_digest" in r)
                source.reset_mock();output.seek(0);output.truncate(0)
                self.assertEqual(m.main(["--all-participants","--use-snapshot","--apply","--confirm-plan",digest]),0)
                source.assert_not_called()
                self.assertEqual(target.data["app.participants"][0]["user_id"],"P0001")
                self.assertIn("not_checked_frozen_snapshot",output.getvalue())

    # 計画に生の個人情報を出力しないことを確認する関数
    def test_plan_counts_not_contents(self):
        rows=[("app.participants",{"user_id":"P0001","display_name":"PRIVATE_NAME"})]
        report=m.plan(rows,["P0001"],{})
        self.assertEqual(report["counts"]["app.participants"],1)
        self.assertNotIn("PRIVATE_NAME",json.dumps(report))
        self.assertIn("rag.pinecone_archive",report["excluded"])

if __name__=="__main__":unittest.main()
