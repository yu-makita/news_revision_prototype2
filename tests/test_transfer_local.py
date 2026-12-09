"""ファイル設定・追跡確認を外部接続せず検証する。"""
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from migration_tools import transfer_local as local
from migration_tools import participant_transfer as cli
import connection_guard as guard

class LocalTests(unittest.TestCase):
    # prototype2内の一時ディレクトリだけで設定ファイルを用意する関数
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix=".transfer-test-",dir=local.ROOT)
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/".gitignore").write_text("/.local_transfer/\n",encoding="utf-8")
        (self.root/".local_transfer").mkdir()
        p=patch.object(local,"ROOT",self.root);p.start();self.addCleanup(p.stop)
        p=patch.object(guard,"ROOT",self.root);p.start();self.addCleanup(p.stop)
        p=patch.dict(os.environ,{},clear=True);p.start();self.addCleanup(p.stop)
        self.source=dict(PROJECT_NAME="news_revision_prototype1",PROJECT_REF="s"*20,PGHOST="db."+"s"*20+".supabase.co",ALLOWED_HOST="db."+"s"*20+".supabase.co",PGUSER=cli.SOURCE_READER_ROLE,PGPASSWORD="mock_password",PGPORT="5432",PGDATABASE="postgres",PGSSLMODE="verify-full")
        self.target=dict(PROJECT_NAME="news_revision_prototype2",PROJECT_CONFIG_SOURCE="local",PROJECT_SUPABASE_REF="t"*20,PROJECT_ENVIRONMENT_ID="11111111-1111-4111-8111-111111111111",PGHOST="db."+"t"*20+".supabase.co",PROJECT_ALLOWED_DB_HOSTS="db."+"t"*20+".supabase.co",PGUSER="postgres",PGPASSWORD="mock_target_password",PGPORT="5432",PGDATABASE="postgres",PGSSLMODE="verify-full",RAG_BACKEND="pgvector")
        for name in ("source","target"):(self.root/".local_transfer"/(name+"-ca.crt")).write_text("MOCK CA",encoding="utf-8")
        p=patch("ssl.create_default_context");p.start();self.addCleanup(p.stop)
    # TOMLを秘密値を出力せず生成する関数
    def write_config(self,label,values):
        path=self.root/".local_transfer"/(label+".toml")
        path.write_text("\n".join(k+" = "+json.dumps(v) for k,v in values.items()),encoding="utf-8")
        return path
    # ファイル読込と既定CAパスの自動解決を確認する関数
    def test_file_configuration(self):
        self.write_config("source",self.source);self.write_config("target",self.target)

        with local.local_configuration():
            self.assertEqual(cli.source_settings()["user"],cli.SOURCE_READER_ROLE)
            target=guard.connection_settings()
            self.assertEqual(target["host"],self.target["PGHOST"])
            self.assertEqual(Path(target["sslrootcert"]),self.root/".local_transfer/target-ca.crt")
            self.assertEqual(target["sslmode"],"verify-full")
        self.assertIsNone(local._source.get())
        self.assertNotIn("PGPASSWORD",os.environ)
    def test_target_configuration_without_project_settings(self):
        self.write_config('source',self.source)
        target={k:v for k,v in self.target.items() if not k.startswith('PROJECT_')}
        self.write_config('target',target)
        with local.local_configuration():
            self.assertEqual(guard.connection_settings()['host'],target['PGHOST'])
            self.assertEqual(cli.source_settings()['sslmode'],'verify-full')
            reference,identity=cli.target_binding(guard.validate_project())
            self.assertEqual(reference,'t'*20)
            self.assertEqual(len(identity),64)
    # 設定失敗でもファイルを変えずパスワードだけを直せることを確認する関数
    def test_retry_preserves_files(self):
        source=self.write_config("source",dict(self.source,PGPASSWORD=""));target=self.write_config("target",self.target)
        before=(source.read_bytes(),target.read_bytes())
        with self.assertRaisesRegex(local.LocalConfigError,"missing_source_key:PGPASSWORD"):
            with local.local_configuration():pass
        self.assertEqual(before,(source.read_bytes(),target.read_bytes()))
        self.write_config("source",self.source)
        with local.local_configuration():self.assertEqual(cli.source_settings()["password"],"mock_password")
    # 不正TOMLの例外に入力内容を含めない関数
    def test_invalid_toml_redacted(self):
        p=self.root/".local_transfer/source.toml";p.write_text('PGPASSWORD = "SECRET_BROKEN',encoding="utf-8")
        with self.assertRaises(local.LocalConfigError) as error:local.read_toml(p,local.SOURCE_KEYS)
        self.assertNotIn("SECRET_BROKEN",str(error.exception))
    # CA未配置とSSL無効化を明確に拒否する関数
    def test_tls_required(self):
        self.write_config("source",self.source);self.write_config("target",self.target)
        (self.root/".local_transfer/source-ca.crt").unlink()
        with self.assertRaisesRegex(local.LocalConfigError,"missing_ca:source"):
            with local.local_configuration():pass
        (self.root/".local_transfer/source-ca.crt").write_text("MOCK")
        self.write_config("source",dict(self.source,PGSSLMODE="disable"))
        with local.local_configuration(),self.assertRaises(cli.TransferError):cli.source_settings()
    # 既存の新DB設定をコピーせず再利用する関数
    def test_reuse_root_environment(self):
        self.write_config("source",self.source)
        (self.root/".env").write_text("# existing",encoding="utf-8")
        with patch.object(guard,"configuration",return_value=self.target.copy()):
            with local.local_configuration():self.assertIsNotNone(local._source.get())
        self.assertFalse((self.root/".local_transfer/target.toml").exists())
    # 継承された異なる旧パスワードを黙って混用しない関数
    def test_conflicting_source_environment(self):
        self.write_config("source",self.source);self.write_config("target",self.target)
        with patch.dict(os.environ,{"MIGRATION_SOURCE_PGPASSWORD":"OLD_SECRET"}),self.assertRaisesRegex(local.LocalConfigError,"conflicting_source_environment:PGPASSWORD"):
            with local.local_configuration():pass
    # 同一project-refや管理者の旧読取を禁止する関数
    def test_ref_and_reader_checks_preserved(self):
        self.write_config("target",self.target)
        for source in (dict(self.source,PROJECT_REF="t"*20),dict(self.source,PGUSER="postgres")):
            self.write_config("source",source)
            with local.local_configuration(),self.assertRaises(cli.TransferError):cli.source_settings()
    # Gitを実行せずインデックスだけで秘密ファイル追跡を検出する関数
    def test_index_tracking(self):
        git=self.root/".git";git.mkdir()
        def index(name):
            entry=b"\0"*60+struct.pack("!H",len(name))+name.encode()+b"\0"
            entry+=b"\0"*((-len(entry))%8)
            import hashlib
            payload=struct.pack("!4sII",b"DIRC",2,1)+entry
            (git/"index").write_bytes(payload+hashlib.sha1(payload).digest())
        index("app.py");self.assertEqual(local.tracking_check(),"index_checked_not_tracked")
        index(".local_transfer/source.toml")
        with self.assertRaisesRegex(local.LocalConfigError,"secret_config_already_tracked"):local.tracking_check()
    # 未対応インデックス形式を確認成功と扱わない関数
    def test_unknown_index_fails_closed(self):
        git=self.root/".git";git.mkdir();(git/"index").write_bytes(struct.pack("!4sII",b"DIRC",4,0))
        with self.assertRaisesRegex(local.LocalConfigError,"index_format_unverified"):local.tracking_check()
    # split-indexを無視して追跡なしと判定しない関数
    def test_split_index_fails_closed(self):
        import hashlib
        git=self.root/".git";git.mkdir()
        raw=struct.pack("!4sII",b"DIRC",2,0)+b"link"+struct.pack("!I",0)
        (git/"index").write_bytes(raw+hashlib.sha1(raw).digest())
        with self.assertRaisesRegex(local.LocalConfigError,"index_format_unverified"):local.tracking_check()

    # 既存Secretsは無関係の設定を含んでいても再利用する関数
    def test_reuse_secrets(self):
        self.write_config("source",self.source)
        directory=self.root/".streamlit";directory.mkdir()
        (directory/"secrets.toml").write_text("\n".join(k+" = "+json.dumps(v) for k,v in dict(self.target,APP_DB_POOL_MAX_SIZE="2").items()),encoding="utf-8")
        with local.local_configuration():self.assertEqual(guard.connection_settings()["host"],self.target["PGHOST"])

    # 初期化を繰り返しても入力済みファイルは変えない関数
    def test_initialize_does_not_overwrite(self):
        templates=self.root/"migration_tools/transfer_templates";templates.mkdir(parents=True)
        for label in ("source","target"):(templates/(label+".toml.example")).write_text("# blank template")
        self.assertEqual(len(local.initialize()["created_templates"]),2)
        p=self.root/".local_transfer/source.toml";p.write_text("# user edited")
        self.assertEqual(local.initialize()["created_templates"],[])
        self.assertEqual(p.read_text(),"# user edited")
    # 設定確認コマンドから接続関数を呼ばないことを確認する関数
    def test_check_config_offline(self):
        from io import StringIO
        self.write_config("source",self.source);self.write_config("target",self.target)
        with patch.object(cli,"connect") as connect,patch.object(cli,"source_snapshot") as source,patch("sys.stdout",new_callable=StringIO) as output:
            self.assertEqual(cli.main(["--check-config"]),0)
            self.assertIn("configuration_valid_offline",output.getvalue())
            self.assertNotIn("mock_password",output.getvalue())
        connect.assert_not_called();source.assert_not_called()

if __name__=="__main__":unittest.main()
