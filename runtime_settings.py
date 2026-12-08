"""Portable settings for Streamlit Cloud, Actions and local development."""
import hashlib
import os
from pathlib import Path
import tempfile
import ssl
import threading

_certificate_lock = threading.RLock()
_certificate_cache = {}


# プロジェクト内の明示設定だけを取得する関数
def setting(name, default=None):
    from connection_guard import setting as guarded
    return guarded(name, default)


# CAを検証し所有者だけが読める一時ファイルに保存する関数
def configure_certificate():
    from connection_guard import install_runtime_certificate
    with _certificate_lock:
        certificate=setting("SUPABASE_DB_CA_CERT","")
        if not certificate:return
        try:
            if not isinstance(certificate,str) or "PRIVATE KEY" in certificate:
                raise ValueError()
            ssl.create_default_context(cadata=certificate)
        except Exception:
            raise ValueError("guard: invalid_ca_certificate") from None
        digest=hashlib.sha256(certificate.encode()).hexdigest()
        cached=_certificate_cache.get(digest)
        if cached:
            directory,path=cached
            try:
                if path.is_symlink() or not path.is_file() or path.read_bytes()!=certificate.encode("utf-8"):
                    raise ValueError("guard: temporary_ca_file_changed")
            except OSError:
                raise ValueError("guard: temporary_ca_file_unavailable") from None
        else:
            directory=None
            try:
                directory=tempfile.TemporaryDirectory(prefix="prototype2-ca-",dir=tempfile.gettempdir())
                Path(directory.name).chmod(0o700)
                path=Path(directory.name)/"root.crt"
                descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(descriptor,"w",encoding="utf-8",newline="") as stream:stream.write(certificate)
                path.chmod(0o600)
                _certificate_cache[digest]=(directory,path)
            except Exception:
                if directory is not None:directory.cleanup()
                raise ValueError("guard: temporary_ca_file_unavailable") from None
        # 登録された派生パスだけを.env/Secretsの元のパスより優先する。
        install_runtime_certificate(str(path),certificate)
        os.environ["PGSSLROOTCERT"]=str(path)
        return str(path)


# Secretsの読込とCA設定を接続保護検証より先に完了する関数
def bootstrap_streamlit():
    import streamlit as st
    with _certificate_lock:
        try:secrets=dict(st.secrets)
        except FileNotFoundError:secrets={}
        pem=secrets.get("SUPABASE_DB_CA_CERT") or setting("SUPABASE_DB_CA_CERT","")
        for key,value in secrets.items():
            if isinstance(value,(str,int,float,bool)):
                # PEMから導出するため、この項目に限り元のパスは使用しない。
                if key=="PGSSLROOTCERT" and pem:continue
                if key in os.environ and os.environ[key]!=str(value):
                    raise ValueError("guard: conflicting_secrets")
                os.environ[key]=str(value)
        configure_certificate()


def validate_public_configuration():
    from connection_guard import validate_project
    validate_project()
    if setting("APP_ENV", "local") != "public":
        return
    required = {"RAG_BACKEND": "pgvector", "VALUE_SCHEMA_V2_ENABLED": "1", "CORRECTION_DEFERRED_SYNC_ENABLED": "1"}
    if any(str(setting(k)) != v for k, v in required.items()):
        raise ValueError("公開用のRAG・後続処理設定を確認してください。")
    if setting("LLM_PROVIDER", "groq") not in ("groq", "gemini"):
        raise ValueError("公開環境ではGroqまたはGeminiを選択してください。")
    if not setting("ADMIN_ACCESS_CODE", ""):
        raise ValueError("公開用の管理者コードを設定してください。")
    for key in ("ADMIN_ACCESS_CODE", "GEMINI_API_KEY"):
        if str(setting(key, "")).startswith("REPLACE_"):
            raise ValueError("公開用Secretsの例示値を置き換えてください。")
    from migration_tools.postgres import connection_settings, validate_connection_settings
    settings = connection_settings()
    validate_connection_settings(settings)
    if str(settings["port"]) != "5432":
        raise ValueError("SupabaseのSession pooler（5432）を設定してください。")
