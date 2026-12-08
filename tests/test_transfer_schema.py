"""全表の互換性・SQL事前検証・補完SQL・暗号化キャッシュの隔離検証。"""
import copy
import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock,patch
from migration_tools import transfer_schema as schema
from migration_tools import participant_transfer as cli
from migration_tools import transfer_snapshot as snapshot

# 検証用の最小カタログを生成する関数
def metadata(columns=None,pk=None,fks=None):
    return dict(columns=columns or [["id","uuid",True,False,False],["text","text",False,False,False]],pk=pk or ["id"],fks=fks or [],defaults={},checks=[],indexes=[],check_definitions=[])

class SchemaTests(unittest.TestCase):
    # カラム順・PK順・FK順・型同義語を互換とする関数
    def test_order_and_aliases(self):
        source={"app.participants":metadata([["a","int4",True,False,False],["b","text",False,False,False]],pk=["a","b"],fks=[("p",["a","b"],["x","y"])])}
        target=copy.deepcopy(source);target["app.participants"]["columns"].reverse();target["app.participants"]["columns"][1][1]="integer"
        target["app.participants"]["pk"].reverse();target["app.participants"]["fks"]=[("p",["b","a"],["y","x"])]
        self.assertTrue(schema.compare(source,target)["compatible"])

    # 不足表・不足列・型差を最初の1件で止めず返す関数
    def test_all_incompatibilities_reported(self):
        source={"app.participants":metadata(),"app.other":metadata()}
        target={"app.participants":metadata([["id","integer",True,False,False]])}
        report=schema.compare(source,target)
        self.assertEqual({x["kind"] for x in report["errors"]},{"missing_table","missing_column","incompatible_type"})

    # ロスのない型拡張だけを許可する関数
    def test_type_matrix(self):
        for a,b in (("int4","bigint"),("varchar","text"),("character varying(10)","character varying(20)"),("extensions.vector(1024)","extensions.vector(1024)"),("vector(1024)","extensions.vector(1024)"),("timestamptz","timestamp with time zone")):
            self.assertTrue(schema.compatible_type(a,b),(a,b))
        for a,b in (("bigint","integer"),("text","uuid"),("jsonb","json"),("extensions.vector(1024)","extensions.vector(768)"),("timestamp without time zone","timestamp with time zone")):
            self.assertFalse(schema.compatible_type(a,b),(a,b))

    # 任意の追加列・厳しいNULL/CHECKはデータ検査に回す関数
    def test_optional_extra_and_checks(self):
        source={"app.participants":metadata()};target=copy.deepcopy(source)
        target["app.participants"]["columns"].append(["extra","text",False,False,False])
        target["app.participants"]["columns"][1][2]=True
        target["app.participants"]["checks"]=["length(text)<10"]
        report=schema.compare(source,target)
        self.assertTrue(report["compatible"])
        self.assertEqual(len(report["warnings"]),3)

    # ビューの欠落とsecurity_invokerの弱体化を拒否する関数
    def test_view_audit(self):
        source={"app.participants":metadata()};target=copy.deepcopy(source)
        source["app.participants"]["view_definitions"]={"app.current_corrections":{"definition":"SELECT 1","security_invoker":True}}
        self.assertEqual(schema.compare(source,target)["errors"][0]["kind"],"missing_view")
        target["app.participants"]["view_definitions"]={"app.current_corrections":{"definition":"SELECT 1","security_invoker":False}}
        self.assertEqual(schema.compare(source,target)["errors"][0]["kind"],"view_security_mismatch")

    # 型変換・NULL・CHECKがSQLで事前に検査されることを確認する関数
    def test_server_preflight_checks(self):
        meta=metadata();meta["checks"]=["text <> ''"]
        conn=Mock();conn.transaction.return_value=nullcontext();conn.execute.return_value.fetchone.return_value=(1,1)
        errors=schema.validate_data(conn,[("app.participants",{"id":None,"text":""})],{"app.participants":meta})
        self.assertEqual({e["kind"] for e in errors},{"not_null","check"})
        query=conn.execute.call_args.args[0].as_string(None)
        self.assertIn("jsonb_populate_recordset",query);self.assertIn("IS FALSE",query)
        self.assertNotIn("INSERT",query)

    # PostgreSQLの型エラーを秘密値を出さず全表分集約する関数
    def test_type_errors_accumulated(self):
        from psycopg.errors import InvalidTextRepresentation
        conn=Mock();conn.transaction.side_effect=lambda:nullcontext();conn.execute.side_effect=InvalidTextRepresentation("PRIVATE UUID OR TEXT")
        errors=schema.validate_data(conn,[("a",{"id":"wrong"}),("b",{"id":"wrong"})],{"a":metadata(),"b":metadata()})
        self.assertEqual(len(errors),2);self.assertTrue(all(e["sqlstate"]=="22P02" for e in errors))
        self.assertNotIn("PRIVATE",json.dumps(errors))

    # UNIQUEとNULLS NOT DISTINCTの衝突を事前検出する関数
    def test_unique_preflight(self):
        meta=metadata();meta["indexes"]=[dict(unique=True,primary=True,valid=True,expressions=["id"],predicate=None,nulls_equal=False,definition="unused")]
        conn=Mock();conn.transaction.side_effect=lambda:nullcontext();conn.execute.return_value.fetchone.side_effect=[(0,),(True,)]
        errors=schema.validate_data(conn,[("a",{"id":"duplicate"}),("a",{"id":"duplicate"})],{"a":meta})
        self.assertEqual(errors[0]["kind"],"duplicate_unique_key")
        self.assertIn("IS NOT NULL",conn.execute.call_args.args[0].as_string(None))

    # PK重複・NULL・FK欠落を全て集約する関数
    def test_reference_validation(self):
        meta=metadata(fks=[("a",["parent"],["id"])])
        errors=schema.validate_references([("a",{"id":None,"parent":"missing"}),("a",{"id":None,"parent":None})],{"a":meta})
        self.assertEqual({e["kind"] for e in errors},{"null_primary_key","duplicate_primary_key","missing_foreign_key_parent"})

    # 追加SQLを全表CREATE→全PK→FKの順にまとめる関数
    def test_single_additive_repair_order(self):
        source={"app.child":metadata(fks=[("app.parent",["id"],["id"])]),"app.parent":metadata()}
        report=schema.compare(source,{})
        text=schema.repair_sql(source,{},report)
        self.assertLess(text.index('CREATE TABLE "app"."parent"'),text.index('ADD PRIMARY KEY'))
        self.assertLess(text.rindex('ADD PRIMARY KEY'),text.index('ADD FOREIGN KEY'))
        self.assertTrue(text.endswith("COMMIT;\n"))
        self.assertNotIn("DROP ",text);self.assertNotIn("ALTER COLUMN",text)

    # 互換性があれば追加SQL不要であることを確認する関数
    def test_no_sql_for_order_only(self):
        source={"app.participants":metadata()};target=copy.deepcopy(source);target["app.participants"]["columns"].reverse()
        self.assertIsNone(schema.repair_sql(source,target,schema.compare(source,target)))

    # 補完ビューで既存の列順を維持し不足列を最後に追加する関数
    def test_repair_preserves_view_order(self):
        source={"app.participants":metadata()};target=copy.deepcopy(source)
        source["app.participants"]["view_definitions"]={"app.current_corrections":{"definition":"SELECT id,text FROM app.participants","security_invoker":True,"columns":["id","text"]}}
        target["app.participants"]["view_definitions"]={"app.current_corrections":{"definition":"SELECT text FROM app.participants","security_invoker":True,"columns":["text"]}}
        target["app.participants"]["columns"]=target["app.participants"]["columns"][:1]
        text=schema.repair_sql(source,target,schema.compare(source,target))
        self.assertIn('SELECT "text", "id" FROM (',text)
        self.assertIn('ADD COLUMN "text"',text)

    # 既定値のある追加列はINSERTで既定値を使い元列を変えない関数
    def test_extra_default_column_expression(self):
        meta=metadata();meta["columns"].append(["extra","text",True,False,False]);meta["defaults"]["extra"]="'default'::text"
        query=schema.typed_select("app.participants",meta,{"id","text"}).as_string(None)
        self.assertIn("'default'::text AS " + chr(34) + "extra" + chr(34),query)
        self.assertIn('"x"."id"',query)

    # 制約エラーの事前検証は書込み前のREAD ONLYで行う関数
    def test_apply_preflight_is_readonly(self):
        from test_participant_transfer import MemoryConnection
        conn=MemoryConnection();meta={"app.participants":metadata()}
        def read(conn,table,*args):return conn.data[table]
        with patch("connection_guard.verify_environment"),patch.object(cli,"catalog",return_value=meta),patch.object(cli,"read_rows",side_effect=read),patch.object(schema,"validate_data",return_value=[{"table":"app.participants","kind":"not_null","count":1}]),patch.object(cli,"progress"):
            with self.assertRaisesRegex(cli.TransferError,"data_preflight_failed"):
                cli.apply_rows(conn,[("app.participants",{"id":"id","text":"value"})],meta,["P0001"],{},100,dry_run=False)
        self.assertEqual(conn.commands[0],"SET TRANSACTION READ ONLY")
        self.assertFalse(any(c.startswith(("INSERT","DELETE","LOCK")) for c in conn.commands))
        self.assertEqual(conn.rollbacks,1)

    # 補完索引は元の名前と衝突せず構造を保持する関数
    def test_repair_index_name(self):
        statement=schema.index_statement('CREATE UNIQUE INDEX old_name ON app.participants USING btree (id)')
        self.assertIn('CREATE UNIQUE INDEX "transfer_',statement)
        self.assertIn('ON app.participants USING btree (id)',statement)
        self.assertNotIn('old_name ON',statement)

    # MATCH FULLの複合FKで部分NULLがあれば事前に拒否する関数
    def test_match_full_partial_null(self):
        meta=metadata(fks=[("a",["parent_a","parent_b"],["id","text"])])
        meta["foreign_key_definitions"]=["FOREIGN KEY (parent_a, parent_b) REFERENCES a(id, text) MATCH FULL"]
        errors=schema.validate_references([("a",{"id":"id","text":"t","parent_a":"id","parent_b":None})],{"a":meta})
        self.assertEqual(errors[0]["kind"],"partial_null_match_full_foreign_key")

    # 実際のRAG検索と同じ有効プロファイルに絞って内容比較する関数
    def test_rag_fingerprint_uses_active_profile(self):
        with patch.object(cli,"read_rows",return_value=[]) as read:
            cli.view_fingerprints(None,["P0001"],100)
        call=next(c for c in read.call_args_list if c.args[1]=="rag.pgvector_searchable")
        self.assertIn("profile_id=(SELECT active_profile_id",call.args[2].as_string(None))

    # 初期設定エラーでもスナップショット例外クラス未定義で落ちない関数
    def test_configuration_failure_is_safe_json(self):
        from io import StringIO
        from migration_tools import transfer_local
        with patch.object(transfer_local,"local_configuration",side_effect=transfer_local.LocalConfigError("local_config: missing_ca:source")),patch("sys.stdout",new_callable=StringIO) as output:
            self.assertEqual(cli.main(["--all-participants"]),1)
            self.assertEqual(json.loads(output.getvalue())["code"],"local_config: missing_ca:source")

    # UNIQUE判定で不要な大きなベクトルを繰り返し送らない関数
    def test_unique_does_not_resend_embedding(self):
        meta=metadata();meta["columns"].append(["embedding","extensions.vector(1024)",False,False,False])
        meta["indexes"]=[dict(unique=True,primary=True,valid=True,expressions=["id"],predicate=None,nulls_equal=False)]
        conn=Mock();conn.transaction.side_effect=lambda:nullcontext();conn.execute.return_value.fetchone.side_effect=[(0,),(False,)]
        errors=schema.validate_data(conn,[("a",{"id":"id","embedding":"[1,2]"})],{"a":meta})
        self.assertEqual(errors,[])
        first=conn.execute.call_args_list[0].args[1][0];last=conn.execute.call_args_list[-1].args[1][0]
        self.assertIn("embedding",first);self.assertNotIn("embedding",last)

    # 補完FKでMATCH/更新削除/遅延動作を落とさない関数
    def test_repair_preserves_fk_actions(self):
        source={"app.child":metadata(fks=[("app.parent",["id"],["id"])]),"app.parent":metadata()}
        source["app.child"]["foreign_key_rules"]=[dict(parent="app.parent",source=["id"],target=["id"],match="f",update="r",delete="c",deferrable=True,deferred=True)]
        statement=schema.repair_sql(source,{},schema.compare(source,{}))
        self.assertIn("MATCH FULL ON UPDATE RESTRICT ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED",statement)

    # 初期データ衝突も全表まとめて報告し既存データを消さない関数
    def test_all_destination_collisions(self):
        from io import StringIO
        conn=Mock();conn.execute.return_value.fetchall.return_value=[("app.participants",True),("rag.embedding_profiles",True)]
        baseline=[dict(singleton=True,active_batch=None,active_profile_id=None,activated_at=None)]
        with patch.object(cli,"read_rows",return_value=baseline),patch("sys.stdout",new_callable=StringIO) as output,self.assertRaisesRegex(cli.TransferError,"destination_not_empty"):
            cli.check_initial_state(conn,100)
        errors=json.loads(output.getvalue())["errors"]
        self.assertEqual({e["table"] for e in errors},{"app.participants","rag.embedding_profiles"})
        self.assertNotIn("DELETE",conn.execute.call_args.args[0].as_string(None))

    # 想定外のDB制約エラーも接続エラーと混同しない関数
    def test_integrity_failure_codes(self):
        from psycopg.errors import NotNullViolation,ForeignKeyViolation,UniqueViolation,CheckViolation
        for kind,code in ((NotNullViolation,"target_not_null_violation"),(ForeignKeyViolation,"target_foreign_key_violation"),(UniqueViolation,"target_unique_violation"),(CheckViolation,"target_check_violation")):
            report=cli.failure_details(kind("PRIVATE CONTENT"),"target_verify_or_transfer")
            self.assertEqual(report["code"],code)
            self.assertNotIn("PRIVATE CONTENT",json.dumps(report))

    # メタデータの取得が値を出さず全表・ビューを扱う関数
    def test_complete_metadata_queries(self):
        base={"app.participants":metadata()};conn=Mock()
        conn.execute.return_value.fetchall.side_effect=[[("app.participants","text","''::text")],[("app.participants","length(text)<10","c","CHECK (length(text)<10)")],[("app.participants",True,True,True,["id"],None,False,"CREATE UNIQUE INDEX p ON app.participants(id)")],[("app.current_corrections","SELECT id FROM app.participants",True,["id"])],[]]
        result=schema.enrich(conn,base,["app.participants"],["app.current_corrections"])
        self.assertEqual(conn.execute.call_count,5)
        self.assertEqual(result["app.participants"]["checks"],["length(text)<10"])
        self.assertTrue(result["app.participants"]["view_definitions"]["app.current_corrections"]["security_invoker"])

    # INSERTの列は名前で指定し物理順序を使わない関数
    def test_named_insert_source(self):
        text=Path(cli.__file__).read_text(encoding="utf-8")
        self.assertIn('INSERT INTO {} ({}) SELECT {} FROM jsonb_populate_recordset',text)
        self.assertNotIn('INSERT INTO {} SELECT (jsonb_populate_record',text)

    # 対象ビューの余分な既定列は元列だけを照合する関数
    def test_view_projection(self):
        data={view:[{"id":"1","extra":"default"}] for view in cli.VIEWS}
        with patch.object(cli,"read_rows",side_effect=lambda conn,table,*args:data[table]):
            expected=cli.view_fingerprints(None,["P0001"],10)
            expected={k:dict(v,columns=["id"]) for k,v in expected.items()}
            result=cli.view_fingerprints(None,["P0001"],10,expected)
        self.assertEqual(result[cli.VIEWS[0]]["columns"],["id"])

class SnapshotTests(unittest.TestCase):
    # 個人情報のない隔離ディレクトリで暗号化境界をモックする関数
    def setUp(self):
        root=Path(cli.__file__).parent.parent
        self.temp=tempfile.TemporaryDirectory(dir=root,prefix=".snapshot-test-");self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name);self.pins=snapshot.binding("old","new","uuid","all")
        self.package={"ids":["P0001"],"schema":{},"rows":[],"views":{}}
    # 保存ファイルは暗号化APIの結果だけで、設定情報は含めない関数
    def test_roundtrip_binding(self):
        memory={}
        def crypto(value,protect):
            if protect:memory["plain"]=value;return b"encrypted-only"
            if value!=b"encrypted-only":raise ValueError()
            return memory["plain"]
        with patch.object(snapshot,"crypt",side_effect=crypto):
            snapshot.save(self.directory,self.package,self.pins)
            self.assertEqual((self.directory/"transfer_snapshot.dpapi").read_bytes(),b"encrypted-only")
            package,created=snapshot.load(self.directory,self.pins)
            self.assertEqual(package,self.package)
            with self.assertRaises(snapshot.SnapshotError):snapshot.load(self.directory,dict(self.pins,target_ref="another"))
    # 暗号化失敗時に平文保存へ切り替えない関数
    def test_no_plaintext_fallback(self):
        with patch.object(snapshot,"crypt",side_effect=snapshot.SnapshotError("mock")),self.assertRaises(snapshot.SnapshotError):snapshot.save(self.directory,self.package,self.pins)
        self.assertEqual(list(self.directory.iterdir()),[])
    # 読み込めないサイズのキャッシュで正常な既存ファイルを置換しない関数
    def test_snapshot_size_limit_preserves_old(self):
        path=self.directory/"transfer_snapshot.dpapi";path.write_bytes(b"old")
        with patch.object(snapshot,"MAX_BYTES",3),patch.object(snapshot,"crypt",return_value=b"too-large"),self.assertRaisesRegex(snapshot.SnapshotError,"snapshot_size_limit_exceeded"):
            snapshot.save(self.directory,self.package,self.pins)
        self.assertEqual(path.read_bytes(),b"old")

    # 既存データを壊す失敗や途中ファイルを無視しない関数
    def test_failed_write_preserves_snapshot(self):
        path=self.directory/"transfer_snapshot.dpapi";path.write_bytes(b"old-encrypted")
        with patch.object(snapshot,"crypt",side_effect=snapshot.SnapshotError("mock")),self.assertRaises(snapshot.SnapshotError):snapshot.save(self.directory,self.package,self.pins)
        self.assertEqual(path.read_bytes(),b"old-encrypted")

if __name__=="__main__":unittest.main()
