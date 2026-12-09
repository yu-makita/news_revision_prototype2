"""prototype2専用の接続境界。秘密値を例外へ含めない。"""
import os
import re
import ipaddress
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
        if key in values and values[key] != value and not key.startswith("PROJECT_"):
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

# 通常のPostgreSQL接続情報とTLSをネットワーク接続前に検証する関数。
# 呼出互換性のため旧名を維持する。PROJECT_* は接続条件として使用しない。
def validate_project():
    v = configuration()
    if v.get("SUPABASE_DB_CA_CERT") and _scoped_configuration.get() is None:
        from runtime_settings import configure_certificate
        configure_certificate()
        v = configuration()
    host = v.get("PGHOST", "")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host):
            raise ConnectionProtectionError("guard: invalid_database_host") from None
    safe_pg = {"PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGSSLMODE", "PGSSLROOTCERT", "PGCONNECT_TIMEOUT"}
    if any(k.startswith("PG") and k not in safe_pg and value for k, value in v.items()):
        raise ConnectionProtectionError("guard: unsupported_libpq_environment")
    if any(not v.get(k) for k in ("PGDATABASE", "PGUSER", "PGPASSWORD", "PGSSLROOTCERT")):
        raise ConnectionProtectionError("guard: incomplete_database_configuration")
    port = str(v.get("PGPORT") or "5432")
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ConnectionProtectionError("guard: invalid_database_port")
    if v.get("PGSSLMODE", "verify-full") != "verify-full":
        raise ConnectionProtectionError("guard: verify_full_required")
    timeout = str(v.get("PGCONNECT_TIMEOUT") or "15")
    if not timeout.isdecimal() or not 1 <= int(timeout) <= 300:
        raise ConnectionProtectionError("guard: invalid_connect_timeout")
    v.update(PGPORT=port, PGSSLMODE="verify-full", PGCONNECT_TIMEOUT=timeout)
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

# libpqのverify-full接続後もTLSが有効で使用前の接続がidleであることを確認する。
# 識別子テーブルへのSQLやアプリデータへのアクセスは行わない。
def verify_connection(conn):
    try:
        if conn.pgconn.ssl_in_use is not True or int(conn.info.transaction_status) != 0:
            raise ConnectionProtectionError("guard: verified_idle_tls_connection_required")
    except Exception:
        conn.close()
        raise ConnectionProtectionError("guard: connection_not_verified") from None


def verify_environment(conn):
    """旧移行ツール向けの互換名。環境識別子は照合しない。"""
    verify_connection(conn)

# バッチとワーカーの個別有効化を検証する関数
def require_service_enabled(service):
    key = {"batch": "DAILY_NEWS_BATCH_ENABLED", "worker": "CORRECTION_WORKER_ENABLED"}[service]
    if setting(key, "0") != "1":
        raise ConnectionProtectionError("guard: service_disabled")
    validate_project()
