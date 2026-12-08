"""prototype2専用の接続境界。秘密値を例外へ含めない。"""
import os
import re
import uuid
from contextvars import ContextVar
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
_runtime_certificate = None

# 検証済みCAから生成したパスをプロセス内に登録する関数
def install_runtime_certificate(path,certificate):
    global _runtime_certificate
    _runtime_certificate=(path,certificate)

_scoped_configuration = ContextVar("prototype2_scoped_configuration",default=None)

# 移行専用の明示設定を現在の処理の間だけ使用する関数
@contextmanager
def scoped_configuration(values):
    token=_scoped_configuration.set(dict(values))
    try:yield
    finally:_scoped_configuration.reset(token)

class ConnectionProtectionError(RuntimeError):
    pass

# 固定されたプロジェクト内だけから設定を読む関数
def configuration():
    from dotenv import dotenv_values
    if (ROOT / "migration_tools/.env").exists():
        raise ConnectionProtectionError("guard: legacy_configuration_file")
    if _scoped_configuration.get() is not None:
        values=dict(_scoped_configuration.get())
        if values.get("SUPABASE_DB_DSN") or values.get("PGPASSFILE"):
            raise ConnectionProtectionError("guard: forbidden_connection_setting")
        return values
    local = dotenv_values(ROOT / ".env", interpolate=False) if (ROOT / ".env").is_file() else {}
    values = dict(os.environ)
    for key, value in local.items():
        value = value or ""
        generated=(_runtime_certificate is not None
            and values.get("PGSSLROOTCERT")==_runtime_certificate[0]
            and (local.get("SUPABASE_DB_CA_CERT") or values.get("SUPABASE_DB_CA_CERT"))==_runtime_certificate[1])
        if key=="PGSSLROOTCERT" and generated:continue
        if key in values and values[key] != value:
            raise ConnectionProtectionError("guard: conflicting_configuration")
        values[key] = value
    if values.get("SUPABASE_DB_DSN") or values.get("PGPASSFILE"):
        raise ConnectionProtectionError("guard: forbidden_connection_setting")
    return values

# 親ディレクトリを探索せず明示されたローカル設定だけを読み込む関数
def load_project_environment():
    for key, value in configuration().items():
        os.environ.setdefault(key, value)

# 共通の設定を取得する関数
def setting(name, default=None):
    return configuration().get(name, default)

# プロジェクトと接続先をネットワーク接続前に照合する関数
def validate_project():
    v = configuration()
    if v.get("PROJECT_NAME") != "news_revision_prototype2":
        raise ConnectionProtectionError("guard: project_identifier_required")
    if v.get("PROJECT_CONFIG_SOURCE") not in ("local", "environment"):
        raise ConnectionProtectionError("guard: explicit_configuration_source_required")
    ref = v.get("PROJECT_SUPABASE_REF", "")
    if not re.fullmatch(r"[a-z0-9]{20}", ref):
        raise ConnectionProtectionError("guard: project_ref_required")
    try:
        uuid.UUID(v.get("PROJECT_ENVIRONMENT_ID", ""))
    except (ValueError, AttributeError):
        raise ConnectionProtectionError("guard: environment_identifier_required") from None
    if v.get("RAG_BACKEND") != "pgvector":
        raise ConnectionProtectionError("guard: pgvector_required")
    host = v.get("PGHOST", "")
    allowed = v.get("PROJECT_ALLOWED_DB_HOSTS", "").split(",")
    if host not in [x.strip() for x in allowed] or not host:
        raise ConnectionProtectionError("guard: host_not_allowed")
    direct = host == "db." + ref + ".supabase.co"
    pooler = bool(re.fullmatch(r"aws-[a-z0-9-]+\.pooler\.supabase\.com", host))
    user = v.get("PGUSER", "")
    if not direct and not (pooler and user.endswith("." + ref)):
        raise ConnectionProtectionError("guard: project_host_mismatch")
    safe_pg = {"PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGSSLMODE", "PGSSLROOTCERT", "PGCONNECT_TIMEOUT"}
    if any(k.startswith("PG") and k not in safe_pg and value for k, value in v.items()):
        raise ConnectionProtectionError("guard: unsupported_libpq_environment")
    if any(not v.get(k) for k in ("PGDATABASE", "PGUSER", "PGPASSWORD", "PGSSLROOTCERT")):
        raise ConnectionProtectionError("guard: incomplete_database_configuration")
    if v.get("PGPORT") != "5432" or v.get("PGSSLMODE") != "verify-full":
        raise ConnectionProtectionError("guard: verified_session_connection_required")
    return v

# 個別設定だけから接続パラメータを生成する関数
def connection_settings():
    v = validate_project()
    return {"host": v["PGHOST"], "port": v["PGPORT"], "dbname": v["PGDATABASE"],
            "user": v["PGUSER"], "password": v["PGPASSWORD"], "sslmode": "verify-full",
            "sslrootcert": v["PGSSLROOTCERT"], "connect_timeout": v.get("PGCONNECT_TIMEOUT", "15"),
            "application_name": "news_revision_prototype2"}

# 呼び出し元の接続辞書による保護の迂回を禁止する関数
def validate_connection_settings(settings):
    expected = connection_settings()
    if set(settings) - set(expected) or any(str(settings.get(k)) != str(value) for k, value in expected.items() if k != "application_name"):
        raise ConnectionProtectionError("guard: connection_override_forbidden")

# 書き込み前に読取専用トランザクションで環境識別子を照合する関数
def verify_environment(conn):
    try:
        v = validate_project()
        if int(conn.info.transaction_status) != 0:
            raise ConnectionProtectionError("guard: idle_connection_required")
        with conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL statement_timeout='5s'")
            row = conn.execute("SELECT project_name, project_ref, environment_id::text FROM prototype2_guard.environment_identity WHERE singleton = true").fetchone()
            if row != (v["PROJECT_NAME"], v["PROJECT_SUPABASE_REF"], str(uuid.UUID(v["PROJECT_ENVIRONMENT_ID"]))):
                raise ConnectionProtectionError("guard: database_identity_mismatch")
    except Exception:
        conn.close()
        raise ConnectionProtectionError("guard: database_identity_not_verified") from None

# バッチとワーカーの個別有効化を検証する関数
def require_service_enabled(service):
    key = {"batch": "DAILY_NEWS_BATCH_ENABLED", "worker": "CORRECTION_WORKER_ENABLED"}[service]
    if setting(key, "0") != "1":
        raise ConnectionProtectionError("guard: service_disabled")
    validate_project()
