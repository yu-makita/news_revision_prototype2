"""実Secrets・DBに触れずCloud起動時のCA処理を検証する。"""
import os
import re
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import certifi
import runtime_settings as settings
import connection_guard as guard

class CloudCertificateTests(unittest.TestCase):
    # 公開CAだけをfixtureにし設定と一時ファイルを隔離する関数
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path(settings.__file__).parent,prefix=".cloud-ca-test-")
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        public_bundle=Path(certifi.where()).read_text(encoding="ascii")
        self.pem=re.search(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",public_bundle,re.S).group(0)+"\n"
        # OpenSSL on Windows needs SYSTEMROOT even in an otherwise isolated test.
        self.system_env={key:os.environ[key] for key in ('SYSTEMROOT','WINDIR') if key in os.environ}
        for context in (patch.dict(os.environ,self.system_env,clear=True),patch.object(guard,"ROOT",self.root),patch.object(guard,"_runtime_certificate",None),patch.object(settings,"_certificate_cache",{}),patch.object(settings.tempfile,"gettempdir",return_value=str(self.root))):
            context.start();self.addCleanup(context.stop)
        ref="n"*20
        self.secrets=dict(PGHOST="db."+ref+".supabase.co",PGUSER="postgres",PGPASSWORD="fixture-only",PGDATABASE="postgres",PGPORT="5432",PGSSLMODE="verify-full",RAG_BACKEND="pgvector",PGSSLROOTCERT="",SUPABASE_DB_CA_CERT=self.pem)

    # Secrets読込→実CA検証→ファイル化→接続保護の順で成功する関数
    def test_bootstrap_before_guard(self):
        with patch("streamlit.secrets",self.secrets):settings.bootstrap_streamlit()
        path=Path(os.environ["PGSSLROOTCERT"])
        self.assertEqual(path.read_bytes(),self.pem.encode())
        self.assertEqual(path.parent.parent,self.root)
        if os.name!="nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode),0o700)
        config=guard.connection_settings()
        self.assertEqual(config["sslrootcert"],str(path));self.assertEqual(config["sslmode"],"verify-full")

    # Streamlit再実行でも空のパスとの競合や無駄なファイル作成がない関数
    def test_rerun_reuses_certificate(self):
        with patch("streamlit.secrets",self.secrets):
            settings.bootstrap_streamlit();first=os.environ["PGSSLROOTCERT"]
            settings.bootstrap_streamlit()
        self.assertEqual(first,os.environ["PGSSLROOTCERT"])
        self.assertEqual(len(settings._certificate_cache),1)
        guard.validate_project()

    # .envの空パスも派生値だけで解決し実ファイルを書き換えない関数
    def test_local_empty_path_without_modification(self):
        values=dict(self.secrets)
        content="\n".join(k+"='"+v+"'" for k,v in values.items() if k!="SUPABASE_DB_CA_CERT")+"\nSUPABASE_DB_CA_CERT='"+self.pem+"'\n"
        env=self.root/".env";env.write_text(content,encoding="utf-8")
        before=env.read_bytes()
        with patch("streamlit.secrets",{}):
            settings.bootstrap_streamlit();guard.validate_project();settings.bootstrap_streamlit()
        self.assertEqual(env.read_bytes(),before)
        self.assertTrue(Path(guard.setting("PGSSLROOTCERT")).is_file())

    # 壊れた証明書を固定エラーで拒否し内容を表示しない関数
    def test_invalid_certificate_redacted(self):
        invalid="-----BEGIN CERTIFICATE-----\nPRIVATE_FIXTURE_INVALID_DATA\n-----END CERTIFICATE-----"
        with patch.dict(os.environ,{"SUPABASE_DB_CA_CERT":invalid}),self.assertRaisesRegex(ValueError,"^guard: invalid_ca_certificate$") as error:
            settings.configure_certificate()
        self.assertNotIn("PRIVATE_FIXTURE",str(error.exception));self.assertNotIn("PGSSLROOTCERT",os.environ)
        self.assertEqual(settings._certificate_cache,{})

    # 一時ファイル失敗で既存パスを壊さない関数
    def test_file_failure_preserves_previous_path(self):
        with patch.dict(os.environ,{"SUPABASE_DB_CA_CERT":self.pem,"PGSSLROOTCERT":"existing-path"}),patch.object(settings.tempfile,"TemporaryDirectory",side_effect=OSError("SENSITIVE_FIXTURE")),self.assertRaisesRegex(ValueError,"^guard: temporary_ca_file_unavailable$"):
            settings.configure_certificate()
        self.assertEqual(settings._certificate_cache,{})

    # SSL無効化と旧ホスト指定は証明書設定後も拒否する関数
    def test_connection_guards_still_enforced(self):
        for overrides in ({"PGSSLMODE":"disable"},{"PGHOST":"postgresql://invalid"}):
            with patch.dict(os.environ,self.system_env,clear=True),patch("streamlit.secrets",dict(self.secrets,**overrides)):
                settings.bootstrap_streamlit()
                with self.assertRaises(guard.ConnectionProtectionError):guard.validate_project()

    # PEMがない既存の明示パス方式を維持する関数
    def test_existing_explicit_path(self):
        secrets={k:v for k,v in self.secrets.items() if k!="SUPABASE_DB_CA_CERT"};secrets["PGSSLROOTCERT"]="existing-path"
        with patch("streamlit.secrets",secrets):settings.bootstrap_streamlit()
        self.assertEqual(os.environ["PGSSLROOTCERT"],"existing-path");self.assertEqual(settings._certificate_cache,{})

    # Windows改行のPEMも再実行で同じファイルを使う関数
    def test_crlf_certificate(self):
        with patch("streamlit.secrets",dict(self.secrets,SUPABASE_DB_CA_CERT=self.pem.replace("\n","\r\n"))):
            settings.bootstrap_streamlit();settings.bootstrap_streamlit()
        self.assertTrue(Path(os.environ["PGSSLROOTCERT"]).is_file())

    # 証明書以外の設定競合を黙って無視しない関数
    def test_host_conflict_remains_rejected(self):
        with patch.dict(os.environ,{"PGHOST":"old.invalid"}),patch("streamlit.secrets",self.secrets),self.assertRaisesRegex(ValueError,"conflicting_secrets"):
            settings.bootstrap_streamlit()

    # 生成後の証明書改変を検出し接続を続行しない関数
    def test_modified_temporary_certificate_rejected(self):
        with patch("streamlit.secrets",self.secrets):
            settings.bootstrap_streamlit()
            Path(os.environ["PGSSLROOTCERT"]).write_bytes(b"modified fixture")
            with self.assertRaisesRegex(ValueError,"temporary_ca_file_changed"):settings.bootstrap_streamlit()

    # 証明書ファイルの読取エラーにも内部メッセージを含めない関数
    def test_cached_file_read_error_redacted(self):
        with patch("streamlit.secrets",self.secrets):
            settings.bootstrap_streamlit()
            with patch.object(Path,"read_bytes",side_effect=OSError("SENSITIVE_FIXTURE")),self.assertRaisesRegex(ValueError,"^guard: temporary_ca_file_unavailable$"):
                settings.bootstrap_streamlit()

    # 移行専用のスコープ設定にCloudの派生値を混ぜない関数
    def test_migration_scope_unaffected(self):
        with patch("streamlit.secrets",self.secrets):settings.bootstrap_streamlit()
        values=dict(self.secrets,PGSSLROOTCERT="migration-path")
        with guard.scoped_configuration(values):self.assertEqual(guard.setting("PGSSLROOTCERT"),"migration-path")

if __name__=="__main__":unittest.main()
