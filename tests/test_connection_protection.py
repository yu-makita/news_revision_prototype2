"""外部接続を行わないprototype2接続境界の検証。"""
import ast
import os
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
import connection_guard as guard

class ProtectionTests(unittest.TestCase):
    # 実際の.envを読まず隔離ディレクトリだけで設定を検証する関数
    def setUp(self):
        import tempfile
        temporary=tempfile.TemporaryDirectory(dir=Path(guard.__file__).parent,prefix=".isolated-guard-")
        self.addCleanup(temporary.cleanup)
        context=patch.object(guard,"ROOT",Path(temporary.name));context.start();self.addCleanup(context.stop)

    # 接続先の実値を使わずテスト設定を作る関数
    def config(self):
        return dict(PGHOST="postgres.example.invalid",
            PGPORT="5432", PGDATABASE="postgres", PGUSER="postgres", PGPASSWORD="mock-only",
            PGSSLROOTCERT="mock-ca.crt", PGSSLMODE="verify-full", RAG_BACKEND="pgvector")

    # 必須設定と誤接続設定を接続前に拒否する関数
    def test_invalid_configurations(self):
        cases = [("PGHOST", ""), ("PGHOST", "postgresql://secret@host/db"), ("PGPORT", "0"),
            ("PGPORT", "65536"), ("PGDATABASE", ""), ("PGUSER", ""), ("PGPASSWORD", ""), ("PGSSLROOTCERT", ""),
            ("SUPABASE_DB_DSN", "postgresql://mock"), ("PGPASSFILE", "mock"),
            ("PGOPTIONS", "-c x=y"), ("PGSSLMODE", "disable"), ("PGSSLMODE", "require"), ("PGCONNECT_TIMEOUT", "0")]
        for key,value in cases:
            with self.subTest(key=key), patch.dict(os.environ, dict(self.config(), **{key:value}), clear=True):
                with self.assertRaises(guard.ConnectionProtectionError): guard.connection_settings()

    # Session poolerも普通のPGHOST/PGUSERで使える。
    def test_pooler_without_project_settings(self):
        v=self.config();v.update(PGHOST="aws-0-ap-northeast-1.pooler.supabase.com", PGUSER="postgres."+"n"*20)
        with patch.dict(os.environ,v,clear=True): self.assertEqual(guard.connection_settings()["host"],v["PGHOST"])

    def test_standard_settings_defaults_and_custom_port(self):
        v=self.config();v.pop('PGPORT');v.pop('PGSSLMODE');v.pop('RAG_BACKEND')
        with patch.dict(os.environ,v,clear=True):
            settings=guard.connection_settings()
            self.assertEqual(settings['port'],'5432');self.assertEqual(settings['sslmode'],'verify-full')
        for host in ('db.example.invalid','127.0.0.1','::1'):
            with patch.dict(os.environ,dict(v,PGHOST=host,PGPORT='55432'),clear=True):
                self.assertEqual(guard.connection_settings()['port'],'55432')

    # 接続辞書による別ホストへの変更を拒否する関数
    def test_override_rejected(self):
        with patch.dict(os.environ,self.config(),clear=True):
            settings=guard.connection_settings();settings["host"]="old.example.com"
            with self.assertRaises(guard.ConnectionProtectionError):guard.validate_connection_settings(settings)

    # TLS確認はデータや環境識別表にアクセスしない。
    def test_tls_verification_without_identity_sql(self):
        for valid in (True,False):
            with self.subTest(valid=valid), patch.dict(os.environ,self.config(),clear=True):
                conn=Mock();conn.info=SimpleNamespace(transaction_status=0);conn.pgconn.ssl_in_use=valid
                if valid: guard.verify_connection(conn);conn.close.assert_not_called()
                else:
                    with self.assertRaises(guard.ConnectionProtectionError):guard.verify_connection(conn)
                    conn.close.assert_called_once()
                conn.execute.assert_not_called()

    # 生接続が識別子検証を通るまで呼び出し元へ返らない関数
    def test_connect_boundary(self):
        from migration_tools.postgres import connect
        with patch.dict(os.environ,self.config(),clear=True), patch("psycopg.connect") as raw, patch.object(guard,"verify_connection",side_effect=guard.ConnectionProtectionError("mock")) as verify:
            with self.assertRaises(guard.ConnectionProtectionError):connect(guard.connection_settings())
            verify.assert_called_once_with(raw.return_value)
        with patch.dict(os.environ,{},clear=True), patch("psycopg.connect") as raw:
            with self.assertRaises(guard.ConnectionProtectionError):connect({})
            raw.assert_not_called()

    # 独立したサービス有効化を確認する関数
    def test_service_flags(self):
        v=self.config()
        with patch.dict(os.environ,v,clear=True):
            for service in ("batch","worker"):
                with self.assertRaises(guard.ConnectionProtectionError):guard.require_service_enabled(service)
        v["DAILY_NEWS_BATCH_ENABLED"]="1"
        with patch.dict(os.environ,v,clear=True):
            guard.require_service_enabled("batch")
            with self.assertRaises(guard.ConnectionProtectionError):guard.require_service_enabled("worker")

    # Pineconeの直接接続も拒否する関数
    def test_pinecone_disabled(self):
        import pinecone_client
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(RuntimeError):pinecone_client.Pinecone(api_key="mock")
            with self.assertRaises(ValueError):pinecone_client.rag_backend()

    # 無効ワーカーがジョブ取得に到達しないことを検証する関数
    def test_disabled_worker_does_not_claim(self):
        import correction_worker
        jobs=Mock()
        with patch.dict(os.environ,self.config(),clear=True):
            with self.assertRaises(guard.ConnectionProtectionError):correction_worker.run_one(jobs)
        jobs.claim.assert_not_called()

    # 廃止した設定は値が残っていても接続条件にならない。
    def test_project_settings_are_ignored(self):
        v=dict(self.config(),PROJECT_NAME='obsolete',PROJECT_CONFIG_SOURCE='unknown',PROJECT_SUPABASE_REF='old',
               PROJECT_ENVIRONMENT_ID='not-a-uuid',PROJECT_ALLOWED_DB_HOSTS='different.invalid')
        with patch.dict(os.environ,v,clear=True):self.assertEqual(guard.connection_settings()['host'],v['PGHOST'])

    # 接続状態の検証失敗も内容を伏せて閉じる。
    def test_connection_state_failure(self):
        conn=Mock();conn.info=SimpleNamespace(transaction_status=2);conn.pgconn.ssl_in_use=True
        with patch.dict(os.environ,self.config(),clear=True):
            with self.assertRaisesRegex(guard.ConnectionProtectionError,"^guard: connection_not_verified$"):guard.verify_environment(conn)
        conn.close.assert_called_once()

    # ルート設定がなければ親設定を探さないことを検証する関数
    def test_no_ancestor_dotenv(self):
        with patch.dict(os.environ,{},clear=True),patch.object(Path,"exists",return_value=False),patch.object(Path,"is_file",return_value=False),patch("dotenv.dotenv_values") as read:
            self.assertEqual(guard.configuration(),{})
            read.assert_not_called()

    # 暗黙のdotenv探索と保護されないプール貸出を防ぐ関数
    def test_static_paths(self):
        root=Path(guard.__file__).parent
        for path in [root/"daily_news_batch.py",root/"pinecone_client.py",*(root/"llm").glob("*.py")]:
            tree=ast.parse(path.read_text(encoding="utf-8"))
            self.assertFalse(any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="load_dotenv" for n in ast.walk(tree)))
        pool=(root/"postgres_pool.py").read_text(encoding="utf-8")
        self.assertIn('configure=__import__("connection_guard").verify_connection',pool)
        self.assertLess(pool.index("verify_connection(conn)",pool.index("def application_connection")),pool.index("yield conn"))

if __name__=="__main__":unittest.main()
