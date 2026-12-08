"""Portable settings for Streamlit Cloud, Actions and local development."""
import hashlib
import os
from pathlib import Path
import tempfile


# プロジェクト内の明示設定だけを取得する関数
def setting(name, default=None):
    from connection_guard import setting as guarded
    return guarded(name, default)


def configure_certificate():
    certificate = setting("SUPABASE_DB_CA_CERT", "")
    if certificate:
        if "-----BEGIN CERTIFICATE-----" not in certificate:
            raise ValueError("Supabase CA証明書の形式を確認してください。")
        path = Path(tempfile.gettempdir()) / ("news-revision-ca-" + hashlib.sha256(certificate.encode()).hexdigest()[:16] + ".crt")
        path.write_text(certificate, encoding="utf-8")
        path.chmod(0o600)
        os.environ["PGSSLROOTCERT"] = str(path)


def bootstrap_streamlit():
    # Must run before importing LLM modules, whose model/provider is read at import.
    import streamlit as st
    try:
        secrets = dict(st.secrets)
    except FileNotFoundError:
        secrets = {}
    for key, value in secrets.items():
        if isinstance(value, (str, int, float, bool)):
            if key in os.environ and os.environ[key] != str(value):
                raise ValueError("guard: conflicting_secrets")
            os.environ[key] = str(value)
    # prototype2ではPGSSLROOTCERTの明示パスを使用する。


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
