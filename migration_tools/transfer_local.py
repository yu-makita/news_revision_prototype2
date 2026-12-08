"""移行専用ローカル設定。ネットワークとGitコマンドを使用しない。"""
import json
import os
import struct
import tomllib
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import connection_guard as guard

ROOT=Path(__file__).resolve().parent.parent
_source=ContextVar("transfer_source_configuration",default=None)
SOURCE_KEYS={"PROJECT_NAME","PROJECT_REF","ALLOWED_HOST","PGHOST","PGPORT","PGDATABASE","PGUSER","PGPASSWORD","PGSSLROOTCERT","PGSSLMODE","DSN","SUPABASE_DB_CA_CERT"}
TARGET_KEYS={"PROJECT_NAME","PROJECT_CONFIG_SOURCE","PROJECT_SUPABASE_REF","PROJECT_ENVIRONMENT_ID","PROJECT_ALLOWED_DB_HOSTS","PGHOST","PGPORT","PGDATABASE","PGUSER","PGPASSWORD","PGSSLROOTCERT","PGSSLMODE","PGCONNECT_TIMEOUT","RAG_BACKEND","DAILY_NEWS_BATCH_ENABLED","CORRECTION_WORKER_ENABLED","SUPABASE_DB_CA_CERT","SUPABASE_DB_DSN","PGPASSFILE"}

class LocalConfigError(RuntimeError):
    pass

# TOMLを固定パスから読み込み値を例外に含めない関数
def read_toml(path,allowed=None):
    try:
        values=tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        raise LocalConfigError("local_config: invalid_toml:"+path.name) from None
    if allowed is None:
        return {k:str(v) for k,v in values.items() if isinstance(v,(str,int,bool))}
    if set(values)-allowed or any(not isinstance(v,(str,int,bool)) for v in values.values()):
        raise LocalConfigError("local_config: unsupported_key_or_type:"+path.name)
    return {k:str(v) for k,v in values.items()}

# 証明書の既定配置か既存パスを検証する関数
def certificate(values,label):
    path=Path(values.get("PGSSLROOTCERT") or (".local_transfer/"+label+"-ca.crt"))
    if not path.is_absolute():path=ROOT/path
    if values.get("SUPABASE_DB_CA_CERT"):
        import ssl
        pem=values["SUPABASE_DB_CA_CERT"]
        try:ssl.create_default_context(cadata=pem)
        except Exception:raise LocalConfigError("local_config: invalid_ca:"+label) from None
        path=ROOT/".local_transfer"/(label+"-ca.crt")
        if not path.exists():path.write_text(pem,encoding="utf-8")
        elif path.read_text(encoding="utf-8").strip()!=pem.strip():
            raise LocalConfigError("local_config: conflicting_ca:"+label)
    try:
        import ssl
        if not path.is_file():raise LocalConfigError("local_config: missing_ca:"+label)
        ssl.create_default_context(cafile=str(path))
    except LocalConfigError:raise
    except Exception:raise LocalConfigError("local_config: invalid_ca:"+label) from None
    values["PGSSLROOTCERT"]=str(path.resolve())
    return values

# Gitインデックスを実行せず読んで秘密設定の追跡有無を調べる関数
def tracking_check():
    ignore=ROOT/".gitignore"
    if not ignore.is_file() or "/.local_transfer/" not in ignore.read_text(encoding="utf-8").splitlines():
        raise LocalConfigError("local_config: ignore_rule_missing")
    git=ROOT/".git"
    if not git.exists():return "not_initialized_ignore_rule_present"
    if git.is_file():
        marker=git.read_text(encoding="utf-8").strip()
        if not marker.startswith("gitdir: "):raise LocalConfigError("local_config: git_metadata_unreadable")
        git=(ROOT/marker[8:]).resolve()
    index=git/"index"
    if not index.exists():return "index_absent_ignore_rule_present"
    try:
        import hashlib
        raw=index.read_bytes()
        if len(raw)<32 or hashlib.sha1(raw[:-20]).digest()!=raw[-20:]:raise ValueError()
        magic,version,count=struct.unpack("!4sII",raw[:12])
        if magic!=b"DIRC" or version not in (2,3):raise ValueError()
        pos=12;paths=[]
        for _ in range(count):
            start=pos;flags=struct.unpack("!H",raw[pos+60:pos+62])[0];pos+=62
            if flags&0x4000:pos+=2
            end=raw.index(b"\0",pos)
            paths.append(raw[pos:end].decode("utf-8"));pos=start+((end+1-start+7)//8)*8
        # split-indexの共有ファイルは未対応なので追跡なしと誤判定しない。
        while pos<len(raw)-20:
            name=raw[pos:pos+4];size=struct.unpack("!I",raw[pos+4:pos+8])[0]
            if name==b"link" or pos+8+size>len(raw)-20:raise ValueError()
            pos+=8+size
        if pos!=len(raw)-20:raise ValueError()
    except Exception:raise LocalConfigError("local_config: index_format_unverified") from None
    if any(p.startswith(".local_transfer/") or p in (".env",".streamlit/secrets.toml","migration_tools/.env") for p in paths):
        raise LocalConfigError("local_config: secret_config_already_tracked")
    return "index_checked_not_tracked"

# 実値を含まない編集用ファイルを既存ファイルを上書きせず作る関数
def initialize():
    tracking=tracking_check()
    directory=ROOT/".local_transfer"
    if directory.is_symlink() or getattr(directory,"is_junction",lambda:False)() or not directory.resolve().is_relative_to(ROOT.resolve()):
        raise LocalConfigError("local_config: linked_directory_forbidden")
    directory.mkdir(exist_ok=True)
    templates=ROOT/"migration_tools"/"transfer_templates"
    created=[]
    for label in ("source","target"):
        if label=="target" and ((ROOT/".env").exists() or (ROOT/".streamlit/secrets.toml").exists()):continue
        path=directory/(label+".toml")
        if path.exists():continue
        with path.open("x",encoding="utf-8") as out:out.write((templates/(label+".toml.example")).read_text(encoding="utf-8"))
        path.chmod(0o600);created.append(label)
    return {"created_templates":created,"existing_files_preserved":True,"tracking":tracking}

# 旧接続は専用ファイルまたは明示された既存プロセス設定からだけ読む関数
def source_configuration():
    value=_source.get()
    if value is not None:return {k:value.get(k,"") for k in SOURCE_KEYS}
    return {k:os.environ.get("MIGRATION_SOURCE_"+k,"") for k in SOURCE_KEYS}

# 新旧設定を分離して読み込み失敗してもファイルを変更しない関数
@contextmanager
def local_configuration():
    source_path=ROOT/".local_transfer/source.toml"
    if not source_path.exists():
        yield
        return
    tracking_check()
    source=read_toml(source_path,SOURCE_KEYS)
    for key,value in source.items():
        old=os.environ.get("MIGRATION_SOURCE_"+key)
        if old and old!=value:raise LocalConfigError("local_config: conflicting_source_environment:"+key)
    target_path=ROOT/".local_transfer/target.toml"
    if target_path.exists():
        target=read_toml(target_path,TARGET_KEYS)
        for key,value in target.items():
            if os.environ.get(key) and os.environ[key]!=value:
                raise LocalConfigError("local_config: conflicting_target_environment:"+key)
    elif (ROOT/".env").exists():target=guard.configuration()
    elif (ROOT/".streamlit/secrets.toml").exists():target=read_toml(ROOT/".streamlit/secrets.toml")
    else:raise LocalConfigError("local_config: target_configuration_missing")
    for name in ("PROJECT_NAME","PROJECT_REF","PGHOST","PGUSER","PGPASSWORD"):
        if not source.get(name):raise LocalConfigError("local_config: missing_source_key:"+name)
    for name in ("PROJECT_NAME","PROJECT_SUPABASE_REF","PROJECT_ENVIRONMENT_ID","PGHOST","PGUSER","PGPASSWORD"):
        if not target.get(name):raise LocalConfigError("local_config: missing_target_key:"+name)
    target=certificate(target,"target");source=certificate(source,"source")
    token=_source.set(source)
    try:
        with guard.scoped_configuration(target):yield
    finally:_source.reset(token)
