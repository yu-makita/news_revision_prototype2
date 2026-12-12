"""参加者を明示指定する旧DB読取専用→新DB原子的移行。既定はdry-run。"""
import argparse
import hashlib
import json
import os
import re
from contextlib import contextmanager, ExitStack

SOURCE_READER_ROLE = "prototype2_transfer_reader"
from psycopg import sql
from migration_tools.postgres import connect, connection_settings
from connection_guard import ConnectionProtectionError, validate_project

OWNER_TABLES = tuple("app." + n for n in (
    "participants", "speech_style_profiles", "correction_identities", "news_presentations",
    "news_selection_events", "news_opinion_records", "value_feedback", "correction_evidence",
    "correction_revisions", "correction_versions", "correction_heads", "individual_values",
    "individual_value_evidence", "individual_value_feedback_links", "common_values",
    "common_value_feedback", "common_value_heads", "common_value_evidence", "news_sessions",
    "news_session_heads", "news_selection_resolutions")) + (
    "rag.documents", "rag.pgvector_memories", "rag.pgvector_versions", "rag.pgvector_heads")
SHARED_TABLES = ("private.migration_batches", "private.migration_raw_rows", "app.news_articles",
                 "app.daily_news", "rag.embedding_profiles", "rag.pinecone_imports", "rag.pgvector_backend")
TABLES = OWNER_TABLES + SHARED_TABLES
VIEWS = ("app.current_corrections", "app.current_individual_values", "app.current_common_values", "rag.pgvector_searchable")
EXCLUDED = ["experiment.*", "private.correction_jobs", "rag.outbox", "rag.sync_receipts",
            "rag.pinecone_archive", "private.migration_source_files", "private.migration_issues",
            "private.participant_credentials", "private.participant_auth_links", "app.avatar_sharing_grants"]

# 値を含まない固定のエラーだけを返す関数
class TransferError(RuntimeError):
    # 固定コードと秘密を含まない診断属性だけを保持する関数
    def __init__(self,code,*,stage=None,sqlstate=None,relation=None,reason=None):
        super().__init__(code)
        self.stage=stage
        self.relation=relation
        self.reason=reason
        self.sqlstate=sqlstate if isinstance(sqlstate,str) and re.fullmatch(r"[0-9A-Z]{5}",sqlstate) else None

# テーブル名を安全なSQL識別子へ変換する関数
def identifier(table):
    if table not in (*TABLES, *VIEWS):
        raise TransferError("unsupported_relation")
    return sql.Identifier(*table.split("."))

# 行を安定した比較形式へ変換する関数
def canonical(row):
    return json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

# 明示された参加者だけを既存の大文字ID形式へ正規化する関数
def participants(values):
    ids = sorted(set(x.strip().upper() for x in values))
    if not ids or any(not re.fullmatch(r"[A-Z0-9_-]{1,80}", x) for x in ids):
        raise TransferError("explicit_participants_required")
    return ids

# 旧DB専用の環境変数だけから接続先を検証する関数
def target_binding(config):
    """移行計画の結び付け用。接続にPROJECT_*を要求しない。秘密値は含めない。"""
    host=config.get('PGHOST','')
    match=re.fullmatch(r'db\.([a-z0-9]{20})\.supabase\.co',host)
    pooler_ref=config.get('PGUSER','').rsplit('.',1)[-1] if host.endswith('.pooler.supabase.com') else ''
    reference=(match[1] if match else pooler_ref if re.fullmatch(r'[a-z0-9]{20}',pooler_ref) else config.get('PROJECT_SUPABASE_REF'))
    digest=hashlib.sha256(canonical([host,str(config.get('PGPORT') or '5432'),config.get('PGDATABASE'),config.get('PGUSER')]).encode()).hexdigest()
    return reference or 'postgres:'+digest, config.get('PROJECT_ENVIRONMENT_ID') or digest


def source_settings():
    from migration_tools.transfer_local import source_configuration
    v = source_configuration()
    target = validate_project()
    if v["DSN"] or v["PROJECT_NAME"] != "news_revision_prototype1":
        raise TransferError("source_configuration_rejected")
    ref, host = v["PROJECT_REF"], v["PGHOST"]
    if not re.fullmatch(r"[a-z0-9]{20}", ref) or ref == target_binding(target)[0]:
        raise TransferError("source_project_must_differ")
    direct = host == "db." + ref + ".supabase.co"
    pooler = bool(re.fullmatch(r"aws-[a-z0-9-]+\.pooler\.supabase\.com", host)) and v["PGUSER"].endswith("." + ref)
    if host != v["ALLOWED_HOST"] or not (direct or pooler):
        raise TransferError("source_host_rejected")
    if v["PGPORT"] != "5432" or v["PGSSLMODE"] != "verify-full" or any(not v[k] for k in ("PGDATABASE", "PGUSER", "PGPASSWORD", "PGSSLROOTCERT")):
        raise TransferError("source_tls_configuration_required")
    expected_user=SOURCE_READER_ROLE + ("."+ref if pooler else "")
    if v["PGUSER"] != expected_user:
        raise TransferError("source_reader_role_required")
    settings=dict(host=host, port="5432", dbname=v["PGDATABASE"], user=v["PGUSER"], password=v["PGPASSWORD"],
                sslrootcert=v["PGSSLROOTCERT"], sslmode="verify-full", connect_timeout=15,
                options="-c default_transaction_read_only=on -c row_security=off", application_name="prototype2_readonly_transfer", autocommit=True)
    # Session poolerがstartup optionsを落としても安全性を失わないよう、下で明示SETする。
    if pooler:settings.pop("options")
    return settings

# 資格情報やDB例外本文を出さず接続失敗を分類する関数
def source_failure_code(exc):
    state=getattr(exc,"sqlstate",None)
    text=str(exc).lower()
    # PoolerのFATALはSQLSTATEがない場合やXX000の場合がある。
    if any(x in text for x in ("password authentication failed","invalid password","sasl authentication failed")):
        return "source_authentication_failed"
    if "tenant or user not found" in text or "tenant not found" in text:
        return "source_pooler_project_or_user_not_found"
    if "remaining connection slots" in text or "max client connections" in text or "maxclients" in text:
        return "source_connection_limit_reached"
    if any(x in text for x in ("certificate","sslrootcert","ssl error","tls")):return "source_tls_configuration_error"
    if "translate host name" in text or "name resolution" in text or "getaddrinfo" in text:return "source_host_resolution_failed"
    if "startup parameter" in text:return "source_session_pooler_startup_rejected"
    if "timeout" in text or "timed out" in text:return "source_connection_timeout" if state!="57014" else "source_query_timeout"
    if "connection refused" in text:return "source_connection_refused"
    codes={"28P01":"source_authentication_failed","28000":"source_authentication_failed",
           "42501":"source_select_permission_required","42P01":"source_table_or_view_missing",
           "42703":"source_column_missing","42883":"source_sql_function_incompatible",
           "42804":"source_sql_type_incompatible","42601":"source_sql_syntax_error",
           "57014":"source_query_timeout","53300":"source_connection_limit_reached",
           "3D000":"source_database_not_found",
           "23502":"source_not_null_violation","23503":"source_foreign_key_violation",
           "23505":"source_unique_violation","23514":"source_check_violation",
           "22P02":"source_invalid_typed_value","22001":"source_value_too_long",
           "22003":"source_numeric_out_of_range","22007":"source_invalid_datetime",
           "22008":"source_datetime_out_of_range","42846":"source_type_conversion_failed"}
    if isinstance(state,str) and state in codes:return codes[state]
    if isinstance(state,str) and state.startswith("08"):return "source_connection_lost"
    return "source_connection_or_database_error"

# 旧DBか新DBかを取り違えず固定の診断情報を返す関数
def failure_details(exc,stage):
    actual_stage=getattr(exc,"stage",None) or stage
    state=getattr(exc,"sqlstate",None)
    state=state if isinstance(state,str) and re.fullmatch(r"[0-9A-Z]{5}",state) else None
    if isinstance(exc,TransferError):code=str(exc)
    elif isinstance(exc,ConnectionProtectionError):code="target_configuration_or_identity_error"
    elif actual_stage.startswith("source"):
        code=source_failure_code(exc)
    elif actual_stage.startswith("target"):
        code=source_failure_code(exc).replace("source_","target_",1)
    else:code="configuration_or_local_error"
    hints={"pooler_project_or_user_not_found":"Session poolerのホスト・project-ref・ユーザー名の組合せを確認してください。",
           "authentication_failed":"該当する設定ファイルのPGPASSWORDだけを確認・修正してください。",
           "table_or_view_missing":"必要な旧DBテーブルまたはビューが存在しません。設定を再入力する必要はありません。",
           "column_missing":"新旧DBで列構造が異なります。",
           "select_permission_required":"移行専用ロールのSELECT権限を確認してください。",
           "connection_timeout":"ネットワーク・接続先・接続制限を確認してください。",
           "tls_configuration_error":"CA証明書と接続ホストの組合せを確認してください。"}
    hint=next((v for k,v in hints.items() if code.endswith(k)),"接続情報を表示せず、stage・code・sqlstateで失敗箇所を確認してください。")
    result=dict(code=code,stage=actual_stage,sqlstate=state,hint=hint)
    if getattr(exc,"relation",None) in TABLES:result["relation"]=exc.relation
    if getattr(exc,"reason",None) in ("table_missing_or_invisible","primary_key_missing","generated_or_identity_column"):
        result["reason"]=exc.reason
    return result

# 管理者や書込権限を持つ旧DBロールを移行読取に使用しない関数
def validate_source_role(conn):
    row=conn.execute("""SELECT rolname,rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls
        FROM pg_roles WHERE rolname=current_user""").fetchone()
    if row != (SOURCE_READER_ROLE,False,False,False,False,True):
        raise TransferError("source_reader_role_attributes_required")
    if conn.execute("SELECT EXISTS(SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname=current_user))").fetchone()[0]:
        raise TransferError("source_reader_membership_forbidden")
    # 個別テーブルごとの往復をやめ、一度の問い合わせで書込み権限を検査する。
    if conn.execute("""SELECT EXISTS(SELECT 1 FROM unnest(%s::text[]) AS t(name)
        WHERE has_table_privilege(current_user,t.name,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'))""",
        (list(TABLES),)).fetchone()[0]:
        raise TransferError("source_reader_write_privilege_forbidden")
    # SELECT権限は実際の読取SQLで検証される。重複した事前照会は不要。

# 旧DBを読取専用の一貫したスナップショットとして開く関数
@contextmanager
def source_snapshot():
    import psycopg
    settings=source_settings()
    try:
        conn = psycopg.connect(**settings)
    except Exception as exc:
        raise TransferError(source_failure_code(exc),stage="source_connect",sqlstate=getattr(exc,"sqlstate",None)) from None
    try:
        with conn.transaction():
            try:
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                conn.execute("SET LOCAL row_security=off")
                conn.execute("SET LOCAL statement_timeout='120s'")
                conn.execute("SET LOCAL TIME ZONE 'UTC'")
                if conn.execute("SELECT current_setting('transaction_read_only')").fetchone() != ("on",):
                    raise TransferError("source_not_readonly")
                validate_source_role(conn)
            except TransferError:
                raise
            except Exception as exc:
                raise TransferError(source_failure_code(exc),stage="source_session_setup",sqlstate=getattr(exc,"sqlstate",None)) from None
            # 呼び出し元（特に新DB）の例外を旧DBエラーへ書き換えない。
            yield conn
    finally:
        conn.close()

# 同じ読取専用スナップショットから参加者IDだけを一覧取得する関数
def list_participants(conn, limit):
    rows=conn.execute("SELECT user_id FROM app.participants ORDER BY user_id LIMIT %s",(limit+1,)).fetchall()
    if len(rows)>limit:raise TransferError("participant_limit_exceeded")
    ids=[r[0] for r in rows]
    if ids and (participants(ids)!=sorted(ids) or len(set(ids))!=len(ids)):
        raise TransferError("source_participant_id_format_unsupported")
    return sorted(ids)

# DBの文字列返却形式の違いをスキーマ差として扱わない関数
def catalog_text(value):
    if isinstance(value,bytes):return value.decode("utf-8")
    if isinstance(value,list):return [catalog_text(x) for x in value]
    if isinstance(value,tuple):return tuple(catalog_text(x) for x in value)
    return value

# 実在する列・主キー・外部キーをカタログから読み取る関数
def catalog(conn, *, strict=True, details=False):
    names=list(TABLES)
    columns=conn.execute("""SELECT n.nspname||'.'||r.relname,a.attname,format_type(a.atttypid,a.atttypmod),
        a.attnotnull,(a.attgenerated <> '') AS is_generated,(a.attidentity <> '') AS is_identity
        FROM pg_attribute a JOIN pg_class r ON r.oid=a.attrelid JOIN pg_namespace n ON n.oid=r.relnamespace
        WHERE n.nspname||'.'||r.relname=ANY(%s) AND a.attnum>0 AND NOT a.attisdropped
        ORDER BY 1,a.attnum""",(names,)).fetchall()
    primary=conn.execute("""SELECT n.nspname||'.'||r.relname,a.attname FROM pg_constraint c
        JOIN pg_class r ON r.oid=c.conrelid JOIN pg_namespace n ON n.oid=r.relnamespace
        CROSS JOIN LATERAL unnest(c.conkey) WITH ORDINALITY z(num,pos)
        JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=z.num
        WHERE c.contype='p' AND n.nspname||'.'||r.relname=ANY(%s) ORDER BY 1,z.pos""",(names,)).fetchall()
    foreign=conn.execute("""SELECT n.nspname||'.'||r.relname,pn.nspname||'.'||pr.relname,
        array_agg(a.attname ORDER BY z.pos),array_agg(b.attname ORDER BY z.pos)
        FROM pg_constraint c JOIN pg_class r ON r.oid=c.conrelid JOIN pg_namespace n ON n.oid=r.relnamespace
        JOIN pg_class pr ON pr.oid=c.confrelid JOIN pg_namespace pn ON pn.oid=pr.relnamespace
        CROSS JOIN LATERAL unnest(c.conkey,c.confkey) WITH ORDINALITY z(src,dst,pos)
        JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=z.src
        JOIN pg_attribute b ON b.attrelid=c.confrelid AND b.attnum=z.dst
        WHERE c.contype='f' AND n.nspname||'.'||r.relname=ANY(%s)
        GROUP BY c.oid,n.nspname,r.relname,pn.nspname,pr.relname ORDER BY 1,2""",(names,)).fetchall()
    result={table:dict(columns=[],pk=[],fks=[]) for table in TABLES}
    for table,*column in catalog_text(columns):result[table]["columns"].append(column)
    for table,name in catalog_text(primary):result[table]["pk"].append(name)
    for table,parent,src,dst in catalog_text(foreign):result[table]["fks"].append((parent,list(src),list(dst)))
    for table,meta in result.items():
        meta["fks"].sort()
        reason=("table_missing_or_invisible" if not meta["columns"] else "primary_key_missing" if not meta["pk"]
                else "generated_or_identity_column" if any(c[3] or c[4] for c in meta["columns"]) else None)
        if reason and strict:raise TransferError("unsupported_schema",relation=table,reason=reason)
    if details:
        from migration_tools.transfer_schema import enrich
        result=enrich(conn,result,TABLES,VIEWS)
    return result

# 行数上限付きでJSON表現を読み出す関数
def read_rows(conn, table, where, args, limit):
    cursor = conn.execute(sql.SQL("SELECT to_jsonb(t) FROM {} t WHERE ").format(identifier(table)) + where + sql.SQL(" LIMIT %s"), (*args,limit+1))
    rows = [r[0] for r in cursor.fetchall()]
    if len(rows)>limit:
        raise TransferError("row_limit_exceeded")
    return rows

# 主キーを使ってスナップショットの行を識別する関数
def row_key(table, row, schema):
    return table, tuple(canonical(row[k]) for k in schema[table]["pk"])

# 全体マニフェストの個人情報を複製せず必要な由来と有効化状態だけを保持する関数
def transform(table, row):
    row = dict(row)
    if table == "private.migration_batches":
        row["manifest_json"] = canonical({"redacted_for_participant_transfer":True,"original_manifest_hash":row["manifest_hash"]})
        row["report_json"] = canonical({"redacted_for_participant_transfer":True})
        row["manifest_hash"] = hashlib.sha256(row["manifest_json"].encode()).hexdigest()
    if table == "rag.pinecone_imports":
        row["manifest"] = {"redacted_for_participant_transfer":True,"original_manifest_hash":row["manifest_hash"]}
        row["manifest_hash"] = hashlib.sha256(canonical(row["manifest"]).encode()).hexdigest()
        old = row.get("verified_report")
        row["verified_report"] = {"all_match":bool(old.get("all_match")),"legacy_report_redacted":True} if isinstance(old,dict) else None
    return row

# user_id列を持たない原本JSONの所有者を検証する関数
def validate_raw_scope(row, ids):
    from migration_tools.prepare import projected_text
    from migration_tools.schema import COLUMNS
    try:
        headers=json.loads(row["headers_json"])
        cells=json.loads(row["cells_json"])
        if not isinstance(headers,list) or not isinstance(cells,list) or len(cells)>len(headers):
            raise ValueError()
        if headers.count("user_id")==1:
            pos=headers.index("user_id")
            owner=(projected_text(cells[pos]) or "").strip().upper()
            if owner not in ids:raise TransferError("raw_row_outside_participant_scope")
            return owner
        if headers==COLUMNS["daily_news"]:
            return None
    except TransferError:
        raise
    except Exception:
        pass
    raise TransferError("raw_row_owner_not_verifiable")

# 指定参加者のデータと必要な外部キー依存行だけを収集する関数
def collect(conn, ids, schema, limit=100000, *, include_daily_news=True):
    data = {}
    parent_columns={}
    for meta in schema.values():
        for parent,src,dst in meta["fks"]:parent_columns.setdefault(parent,set()).add(tuple(dst))
    parent_index={}
    def add(table, rows):
        for row in rows:
            if "user_id" in row and row["user_id"] not in ids:
                raise TransferError("dependency_outside_participant_scope")
            if table=="private.migration_raw_rows":validate_raw_scope(row,ids)
            key=row_key(table,row,schema)
            transformed=transform(table,row)
            if key in data and canonical(data[key][1])!=canonical(transformed):raise TransferError("duplicate_key_different_contents")
            data[key] = (table,transformed)
            for columns in parent_columns.get(table,()):
                parent_index[(table,columns,tuple(canonical(row.get(k)) for k in columns))]=key
            if len(data)>limit: raise TransferError("row_limit_exceeded")
    for table in OWNER_TABLES:
        records=read_rows(conn,table,sql.SQL("user_id = ANY(%s)"),(ids,),limit)
        add(table,records)
        progress(phase="source_read",table=table,count=len(records))
    found = sorted(r["user_id"] for t,r in data.values() if t=="app.participants")
    if found != ids: raise TransferError("participant_not_found_or_not_visible")
    for table in ("rag.pgvector_backend",):
        add(table,read_rows(conn,table,sql.SQL("true"),(),limit))
    news_ids = set()
    for t,row in list(data.values()):
        for key in ("news_id","selected_news_id","recommended_news_id"):
            if row.get(key): news_ids.add(row[key])
    # A refresh keeps the destination's common daily-news feed untouched.
    # Mandatory article dependencies are still collected through foreign keys.
    for table in (("app.daily_news","app.news_articles") if include_daily_news else ()):
        add(table,read_rows(conn,table,sql.SQL("news_id = ANY(%s)"),(sorted(news_ids),),limit))
    checked = set()
    while True:
        pending = [(key,t,row) for key,(t,row) in data.items() if key not in checked]
        if not pending: break
        requests={}
        for key,table,row in pending:
            checked.add(key)
            for parent,src,dst in schema[table]["fks"]:
                if any(row.get(k) is None for k in src):continue
                if parent not in TABLES:raise TransferError("excluded_foreign_key_dependency")
                values=tuple(row[k] for k in src)
                lookup=(parent,tuple(dst),tuple(canonical(v) for v in values))
                if lookup not in parent_index:
                    requests.setdefault((parent,tuple(dst)),{})[lookup]=values
        for (parent,columns),entries in requests.items():
            entries=list(entries.items())
            for start in range(0,len(entries),250):
                batch=entries[start:start+250]
                clause=sql.SQL(" AND ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in columns)
                where=sql.SQL(" OR ").join(sql.SQL("({})").format(clause) for _ in batch)
                args=tuple(value for _,values in batch for value in values)
                records=read_rows(conn,parent,where,args,limit)
                add(parent,records)
                if any(lookup not in parent_index for lookup,_ in batch):raise TransferError("missing_or_invisible_dependency")
                progress(phase="dependency_read",table=parent,count=len(records))
    raw_owners={r["raw_row_id"]:validate_raw_scope(r,ids) for t,r in data.values() if t=="private.migration_raw_rows"}
    for table,row in data.values():
        if table in OWNER_TABLES:
            for field in ("raw_row_id","source_raw_row_id"):
                if row.get(field) and raw_owners.get(row[field]) != row["user_id"]:
                    raise TransferError("raw_row_owner_mismatch")
    return ordered_rows(data,schema)

# 外部キーと自己参照の親行を必ず先に配置する関数
def ordered_rows(data,schema):
    indexes = {}
    for key,(table,row) in data.items():
        for child,meta in schema.items():
            for parent,src,dst in meta["fks"]:
                if parent==table:
                    indexes[(parent,tuple(dst),tuple(canonical(row[k]) for k in dst))]=key
    deps={}
    for key,(table,row) in data.items():
        deps[key]=set()
        for parent,src,dst in schema[table]["fks"]:
            if any(row.get(k) is None for k in src):continue
            p=indexes.get((parent,tuple(dst),tuple(canonical(row[k]) for k in src)))
            if p is None:raise TransferError("dependency_not_collected")
            if p!=key:deps[key].add(p)
    output=[];done=set()
    while len(done)<len(data):
        ready=sorted((k for k in data if k not in done and deps[k]<=done),key=str)
        if not ready:raise TransferError("cyclic_dependency")
        for k in ready:output.append(data[k]);done.add(k)
    return output

# 現在版ビューの行全体を順序によらないハッシュで照合する関数
def view_fingerprints(conn,ids,limit,expected=None):
    result={}
    for table in VIEWS:
        where=sql.SQL("user_id = ANY(%s)")
        if table=="rag.pgvector_searchable":
            where+=sql.SQL(" AND profile_id=(SELECT active_profile_id FROM rag.pgvector_backend WHERE singleton)")
        rows=read_rows(conn,table,where,(ids,),limit)
        columns=sorted(set().union(*(r.keys() for r in rows))) if rows else []
        if expected and table in expected:
            columns=expected[table].get("columns",columns)
            rows=[{k:r.get(k) for k in columns} for r in rows]
        result[table]={"count":len(rows),"sha256":hashlib.sha256(canonical(sorted(canonical(r) for r in rows)).encode()).hexdigest(),"columns":columns}
    return result

# 内容を出力せず移行計画の件数と確認用ダイジェストを作る関数
def plan(rows,ids,views):
    counts={t:sum(table==t for table,row in rows) for t in TABLES}
    fingerprint=hashlib.sha256(canonical({"ids":ids,"rows":sorted((t,canonical(r)) for t,r in rows),"views":views}).encode()).hexdigest()
    participant_counts={uid:{t:sum(table==t and row.get("user_id")==uid for table,row in rows) for t in OWNER_TABLES} for uid in ids}
    dependencies={t:counts[t] for t in SHARED_TABLES}
    rag_summary={"versions":counts["rag.pgvector_versions"], "heads":counts["rag.pgvector_heads"],
                 "profiles":counts["rag.embedding_profiles"],
                 "tombstones":sum(t=="rag.pgvector_versions" and bool(r.get("tombstoned")) for t,r in rows),
                 "active_profile_present":any(t=="rag.pgvector_backend" and bool(r.get("active_profile_id")) for t,r in rows),
                 "active_searchable_count":views.get("rag.pgvector_searchable",{}).get("count")}
    return dict(participants=ids,participant_count=len(ids),counts=counts,participant_counts=participant_counts,dependencies=dependencies,rag_summary=rag_summary,excluded=EXCLUDED,views=views,plan_digest=fingerprint,
                redactions=["private.migration_batches manifest/report", "rag.pinecone_imports manifest/report"])

# 個人情報を含めずテーブル単位の処理進捗を表示する関数
def progress(**fields):
    print(json.dumps({"event":"transfer_progress",**fields},ensure_ascii=False),flush=True)

# 全不一致と補完SQLをまとめて提示する関数
def check_schema(source,target):
    from migration_tools.transfer_schema import compare,repair_sql
    report=compare(source,target)
    print(json.dumps({"event":"schema_comparison",**report},ensure_ascii=False),flush=True)
    if report["errors"]:
        from migration_tools.transfer_local import ROOT,tracking_check
        text=repair_sql(source,target,report)
        if text and any("check_definitions" in meta for meta in source.values()):
            tracking_check()
            directory=ROOT/".local_transfer"
            if directory.is_symlink() or getattr(directory,"is_junction",lambda:False)() or not directory.resolve().is_relative_to(ROOT.resolve()):
                raise TransferError("linked_repair_directory_forbidden")
            directory.mkdir(exist_ok=True)
            path=directory/"schema_repair.sql"
            if path.is_symlink():raise TransferError("linked_repair_file_forbidden")
            path.write_text(text,encoding="utf-8")
            progress(phase="schema_repair_generated",file=".local_transfer/schema_repair.sql")
        raise TransferError("source_target_schema_mismatch")
    return report

# 移行先の初期状態を全対象表まとめて検査する関数
def check_initial_state(conn,limit):
    queries=[sql.SQL("SELECT {}::text AS relation, EXISTS(SELECT 1 FROM {}) AS occupied").format(sql.Literal(table),identifier(table)) for table in TABLES if table!="rag.pgvector_backend"]
    existing=conn.execute(sql.SQL(" UNION ALL ").join(queries)).fetchall()
    errors=[dict(table=table,kind="destination_not_empty") for table,occupied in existing if occupied]
    backend=read_rows(conn,"rag.pgvector_backend",sql.SQL("true"),(),limit)
    if len(backend)!=1 or any(backend[0].get(k) is not None for k in ("active_batch","active_profile_id","activated_at")):
        errors.append(dict(table="rag.pgvector_backend",kind="backend_initial_state_invalid"))
    if errors:
        print(json.dumps({"event":"destination_state","errors":errors},ensure_ascii=False))
        raise TransferError("destination_not_empty")

# 空の新環境に限定して移行し照合失敗も全ロールバックする関数
def apply_rows(conn, rows, schema, ids, expected_views, limit, *, dry_run, verify_only=False):
    # connect()が読取専用の環境識別子照合を成功させた接続だけを受け取る。
    from connection_guard import verify_environment
    verify_environment(conn)
    if not (dry_run or verify_only):
        # DB型変換と任意CHECK式は必ず書込み前のREAD ONLYで検証する。
        apply_rows(conn,rows,schema,ids,expected_views,limit,dry_run=True)
    with conn.transaction():
        if dry_run or verify_only: conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL lock_timeout='15s'")
        if not (dry_run or verify_only):
            conn.execute(sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(sql.SQL(",").join(identifier(t) for t in sorted(TABLES))))
        conn.execute("SET LOCAL row_security=off")
        conn.execute("SET LOCAL TIME ZONE 'UTC'")
        conn.execute("SET LOCAL statement_timeout='120s'")
        target_schema=catalog(conn,strict=False,details=bool(schema.get("app.participants",{}).get("view_definitions") is not None))
        check_schema(schema,target_schema)
        if not verify_only:check_initial_state(conn,limit)
        from migration_tools.transfer_schema import validate_data,validate_references
        errors=validate_references(rows,target_schema)
        if dry_run:errors+=validate_data(conn,rows,target_schema,progress)
        if errors:
            print(json.dumps({"event":"data_validation","errors":errors},ensure_ascii=False))
            raise TransferError("data_preflight_failed")
        if dry_run:return
        from collections import defaultdict
        grouped=defaultdict(list)
        for table,row in rows:grouped[table].append(row)
        if not verify_only:
            # 依存順を保った連続する同じ表の行をまとめて送信する。
            batches=[]
            for table,row in rows:
                if not batches or batches[-1][0]!=table or len(batches[-1][1])>=250:batches.append((table,[]))
                batches[-1][1].append(row)
            inserted=defaultdict(int)
            for table,batch in batches:
                if table=="rag.pgvector_backend":conn.execute(sql.SQL("DELETE FROM {} WHERE singleton").format(identifier(table)))
                names=sorted(batch[0]);columns=sql.SQL(",").join(sql.Identifier(n) for n in names)
                conn.execute(sql.SQL("INSERT INTO {} ({}) SELECT {} FROM jsonb_populate_recordset(NULL::{}, %s::jsonb) x").format(identifier(table),columns,columns,identifier(table)),(canonical(batch),))
                inserted[table]+=len(batch)
                progress(phase="insert",table=table,count=inserted[table],total=len(grouped[table]))
        # 保存内容を表単位で比較し、余計な行も同時に検出する。
        for table in TABLES:
            actual=read_rows(conn,table,sql.SQL("true"),(),limit)
            expected=grouped[table]
            if len(actual)!=len(expected):raise TransferError("count_verification_failed",relation=table)
            columns=sorted(expected[0]) if expected else []
            left=sorted(canonical({k:r.get(k) for k in columns}) for r in actual)
            right=sorted(canonical(r) for r in expected)
            if left!=right:raise TransferError("row_verification_failed",relation=table)
            progress(phase="verify",table=table,count=len(actual))
        if view_fingerprints(conn,ids,limit,expected_views)!=expected_views:raise TransferError("head_or_searchable_verification_failed")

# dry-runを既定とし同一計画の明示確認がある場合だけ書き込む関数
def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    scope=parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--init-config",action="store_true")
    scope.add_argument("--check-config",action="store_true")
    scope.add_argument("--check-tracking",action="store_true")
    scope.add_argument("--participant",action="append")
    scope.add_argument("--all-participants",action="store_true")
    scope.add_argument("--list-participants",action="store_true")
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--apply",action="store_true")
    modes.add_argument("--verify-only",action="store_true")
    parser.add_argument("--confirm-plan")
    cache=parser.add_mutually_exclusive_group()
    cache.add_argument("--save-snapshot",action="store_true")
    cache.add_argument("--use-snapshot",action="store_true")
    parser.add_argument("--max-rows",type=int,default=100000)
    args=parser.parse_args(argv)
    if (args.list_participants or args.init_config or args.check_config or args.check_tracking) and (args.apply or args.verify_only or args.confirm_plan):
        parser.error("--list-participantsは移行・照合・計画承認と併用できません。")
    from migration_tools.transfer_local import local_configuration,initialize,tracking_check,LocalConfigError
    from migration_tools.transfer_snapshot import SnapshotError
    stack=ExitStack()
    stage="configuration"
    try:
        if args.init_config:
            print(json.dumps(initialize(),ensure_ascii=False));return 0
        if args.check_tracking:
            print(json.dumps({"tracking":tracking_check()},ensure_ascii=False));return 0
        stack.enter_context(local_configuration())
        if args.check_config:
            from connection_guard import setting
            connection_settings();source_settings()
            for k in ("DAILY_NEWS_BATCH_ENABLED","CORRECTION_WORKER_ENABLED"):
                if setting(k,"0")!="0":raise LocalConfigError("local_config: service_must_be_disabled:"+k)
            print(json.dumps({"status":"configuration_valid_offline","tracking":tracking_check(),"database_identity":"not_connected_not_verified"},ensure_ascii=False));return 0
        if not 1<=args.max_rows<=1000000:raise TransferError("invalid_row_limit")
        explicit_ids=participants(args.participant) if args.participant else None
        from migration_tools.transfer_snapshot import binding,save,load
        from migration_tools.transfer_local import ROOT
        target_config=validate_project()
        scope="all" if args.all_participants else explicit_ids
        if args.use_snapshot or args.save_snapshot:
            from migration_tools.transfer_local import source_configuration
            source_settings()
            pins=binding(source_configuration()["PROJECT_REF"],*target_binding(target_config),scope)
        else:pins=None
        if args.list_participants and (args.use_snapshot or args.save_snapshot):raise TransferError("snapshot_not_for_participant_listing")
        if args.use_snapshot:
            stage="snapshot_load"
            package,created=load(ROOT/".local_transfer",pins)
            ids,schema,rows,views=package["ids"],package["schema"],package["rows"],package["views"]
            if len(rows)>args.max_rows:raise TransferError("row_limit_exceeded")
            from migration_tools.transfer_schema import validate_references
            if validate_references(rows,schema):raise TransferError("snapshot_reference_validation_failed")
            progress(phase="snapshot_loaded",created_at=created,source_currentness="not_checked_frozen_snapshot")
        else:
            stage="source_connect"
            with source_snapshot() as source:
                stage="source_participants"
                if args.list_participants:
                    ids=list_participants(source,args.max_rows)
                    print(json.dumps({"participants":ids,"participant_count":len(ids),"remote_source_writes":0},ensure_ascii=False))
                    return 0
                ids=list_participants(source,args.max_rows) if args.all_participants else explicit_ids
                if not ids:raise TransferError("no_source_participants")
                stage="source_catalog"
                schema=catalog(source,details=True)
                # 対象データを再取得する前に全表の定義だけを一括比較する。
                stage="target_schema_preflight"
                with connect(connection_settings()) as early:
                    with early.transaction():
                        early.execute("SET TRANSACTION READ ONLY")
                        target_schema=catalog(early,strict=False,details=True)
                        check_schema(schema,target_schema)
                        if not args.verify_only and any("check_definitions" in meta for meta in schema.values()):check_initial_state(early,args.max_rows)
                stage="source_collect"
                rows=collect(source,ids,schema,args.max_rows)
                stage="source_current_views"
                views=view_fingerprints(source,ids,args.max_rows)
            if args.save_snapshot:
                stage="snapshot_save"
                created=save(ROOT/".local_transfer",dict(ids=ids,schema=schema,rows=rows,views=views),pins)
                progress(phase="snapshot_saved",created_at=created)
        report=plan(rows,ids,views)
        report["snapshot_mode"]="frozen" if args.use_snapshot else "live"
        report["plan_digest"]=hashlib.sha256(canonical([report["plan_digest"],schema,*target_binding(target_config)]).encode()).hexdigest()
        print(json.dumps(report,ensure_ascii=False))
        if args.apply and args.confirm_plan!=report["plan_digest"]:raise TransferError("plan_confirmation_required")
        stage="target_connect"
        with connect(connection_settings()) as target:
            stage="target_verify_or_transfer"
            apply_rows(target,rows,schema,ids,views,args.max_rows,dry_run=not (args.apply or args.verify_only),verify_only=args.verify_only)
        print(json.dumps({"status":"applied_and_verified" if args.apply else ("existing_data_verified" if args.verify_only else "dry_run_verified"), "remote_source_writes":0}))
        return 0
    except Exception as exc:
        # 例外本文やSQLパラメータには個人情報・資格情報が含まれ得るため出力しない。
        details=failure_details(exc,stage)
        if isinstance(exc,(LocalConfigError,SnapshotError)):details["code"]=str(exc)
        print(json.dumps({"status":"failed",**details},ensure_ascii=False))
        return 1
    finally:
        stack.close()

if __name__=="__main__":raise SystemExit(main())
