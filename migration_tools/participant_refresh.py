"""Explicit owner-only refresh into the existing schema; encrypted backup is mandatory.

Unlike participant_transfer, never writes existing shared rows or changes DDL.
New migration provenance is permitted only after proving it belongs to the selected
participants. Missing common news, profiles or activation records stop the refresh.
"""
import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from psycopg import sql
from . import participant_transfer as transfer
from .transfer_local import ROOT,local_configuration,tracking_check
from .transfer_snapshot import crypt
from .postgres import connect,connection_settings

PROVENANCE={'private.migration_batches','private.migration_raw_rows'}
RESET=('app.avatar_value_updates','app.avatar_evidence','app.avatar_value_profiles','private.avatar_jobs')
SCHEMAS=('app','private','rag','experiment','prototype2_guard')

def ident(name):return sql.Identifier(*name.split('.'))
def digest(value):return hashlib.sha256(transfer.canonical(value).encode()).hexdigest()
def tables(conn):
    return conn.execute("""SELECT n.nspname||'.'||c.relname,EXISTS(SELECT 1 FROM pg_attribute a
        WHERE a.attrelid=c.oid AND a.attname='user_id' AND NOT a.attisdropped)
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=ANY(%s) AND c.relkind IN ('r','p') ORDER BY 1""",(list(SCHEMAS),)).fetchall()

def schema_digest(conn):
    statements=(
      "SELECT n.nspname,c.relname,c.relkind,c.relrowsecurity,c.relforcerowsecurity,c.relacl::text FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=ANY(%s) ORDER BY 1,2",
      "SELECT n.nspname,c.relname,a.attname,format_type(a.atttypid,a.atttypmod),a.attnotnull,pg_get_expr(d.adbin,d.adrelid) FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum WHERE n.nspname=ANY(%s) AND a.attnum>0 AND NOT a.attisdropped ORDER BY 1,2,a.attnum",
      "SELECT n.nspname,c.relname,x.conname,pg_get_constraintdef(x.oid),x.convalidated FROM pg_constraint x JOIN pg_class c ON c.oid=x.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=ANY(%s) ORDER BY 1,2,3",
      "SELECT schemaname,tablename,indexname,indexdef FROM pg_indexes WHERE schemaname=ANY(%s) ORDER BY 1,2,3",
      "SELECT schemaname,tablename,policyname,permissive,roles::text,cmd,qual,with_check FROM pg_policies WHERE schemaname=ANY(%s) ORDER BY 1,2,3",
      "SELECT schemaname,viewname,definition FROM pg_views WHERE schemaname=ANY(%s) ORDER BY 1,2",
      "SELECT n.nspname,c.relname,t.tgname,pg_get_triggerdef(t.oid) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=ANY(%s) AND NOT t.tgisinternal ORDER BY 1,2,3")
    return digest([conn.execute(q,(list(SCHEMAS),)).fetchall() for q in statements])

def protected_state(conn,ids):
    result={}
    # Server-side hashes avoid exporting other participants' content.
    for table,owned in tables(conn):
        where=sql.SQL('user_id IS NULL OR NOT(user_id=ANY(%s))') if owned else sql.SQL('true')
        q=sql.SQL("SELECT count(*),md5(COALESCE(string_agg(h,'' ORDER BY h),'')) FROM (SELECT md5(to_jsonb(t)::text) h FROM {} t WHERE {}) x").format(ident(table),where)
        result[table]=list(conn.execute(q,(ids,) if owned else ()).fetchone())
    return result

def selected_backup(conn,ids):
    return {t:[r[0] for r in conn.execute(sql.SQL('SELECT to_jsonb(t) FROM {} t WHERE user_id=ANY(%s) ORDER BY to_jsonb(t)::text').format(ident(t)),(ids,)).fetchall()] for t,owned in tables(conn) if owned}

def shared_changes(conn,rows,schema):
    missing=[]
    for table,row in rows:
        if table in transfer.OWNER_TABLES:continue
        keys=schema[table]['pk'];where=sql.SQL(' AND ').join(sql.SQL('{}=%s').format(sql.Identifier(k)) for k in keys)
        actual=conn.execute(sql.SQL('SELECT to_jsonb(t) FROM {} t WHERE ').format(ident(table))+where,tuple(row[k] for k in keys)).fetchone()
        if actual is None:
            if table not in PROVENANCE:raise transfer.TransferError('shared_insert_required',relation=table)
            missing.append((table,row))
        elif any(transfer.canonical(actual[0].get(k))!=transfer.canonical(v) for k,v in row.items()):
            raise transfer.TransferError('shared_update_required',relation=table)
    return missing

def sealed_save(path,data):
    if path.exists() or path.is_symlink():raise transfer.TransferError('backup_path_exists')
    blob=crypt(transfer.canonical(data).encode(),True)
    with path.open('xb') as out:out.write(blob)
    if digest(json.loads(crypt(path.read_bytes(),False)))!=digest(data):raise transfer.TransferError('backup_verification_failed')

def prepare(ids):
    tracking_check()
    with local_configuration(),transfer.source_snapshot() as source,connect(connection_settings()) as target:
        with target.transaction():
            target.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            target.execute('SET LOCAL row_security=off');target.execute("SET LOCAL TIME ZONE 'UTC'")
            ss=transfer.catalog(source,details=True);ts=transfer.catalog(target,details=True)
            transfer.check_schema(ss,ts)
            rows=transfer.collect(source,ids,ss,include_daily_news=False)
            old=transfer.collect(target,ids,ts,include_daily_news=False)
            missing=shared_changes(target,rows,ts)
            from .transfer_schema import validate_data,validate_references
            errors=validate_references(rows,ts)+validate_data(target,rows,ts)
            if errors:raise transfer.TransferError('refresh_preflight_failed')
            backup=selected_backup(target,ids)
            # User-generated avatar content must not be silently discarded.
            for t,rs in backup.items():
                if t.startswith('app.avatar_') and t not in RESET and rs:raise transfer.TransferError('avatar_activity_present',relation=t)
            active=target.execute("SELECT count(*) FROM private.avatar_generation_requests WHERE user_id=ANY(%s) AND status IN ('pending','running')",(ids,)).fetchone()[0]
            if active:raise transfer.TransferError('active_generation_request')
            state=protected_state(target,ids)
            package=dict(version=1,ids=ids,created_at=datetime.now(timezone.utc).isoformat(),source_schema=ss,target_schema=ts,
                rows=rows,old_rows=old,backup=backup,schema_digest=schema_digest(target),protected=state,
                source_views=transfer.view_fingerprints(source,ids,100000),provenance_additions=missing,
                target_binding=list(transfer.target_binding(__import__('connection_guard').validate_project())))
            package=json.loads(transfer.canonical(package))
            path=ROOT/'.local_transfer'/('participant_refresh_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.dpapi')
            sealed_save(path,package)
            report=dict(backup=str(path.relative_to(ROOT)),plan=digest(package),participants=ids,
                counts={u:dict(Counter(t for t,r in rows if r.get('user_id')==u)) for u in ids},
                provenance_additions=dict(Counter(t for t,r in missing)),schema_unchanged=True)
            print(json.dumps(report,ensure_ascii=False),flush=True)
            return report

def insert(conn,table,row):
    names=sorted(row);columns=sql.SQL(',').join(sql.Identifier(n) for n in names)
    conn.execute(sql.SQL('INSERT INTO {} ({}) SELECT {} FROM jsonb_populate_record(NULL::{},%s::jsonb) x').format(ident(table),columns,columns,ident(table)),(transfer.canonical(row),))

def verify(conn,p):
    ids=p['ids'];schema=p['target_schema']
    for table in transfer.OWNER_TABLES:
        expected=[r for t,r in p['rows'] if t==table]
        actual=transfer.read_rows(conn,table,sql.SQL('user_id=ANY(%s)'),(ids,),100000)
        columns=sorted(expected[0]) if expected else []
        if sorted(transfer.canonical({k:r.get(k) for k in columns}) for r in actual)!=sorted(transfer.canonical(r) for r in expected):
            raise transfer.TransferError('refresh_row_verification_failed',relation=table)
    if transfer.view_fingerprints(conn,ids,100000,p['source_views'])!=p['source_views']:raise transfer.TransferError('refresh_view_verification_failed')
    if schema_digest(conn)!=p['schema_digest']:raise transfer.TransferError('schema_changed')
    state=protected_state(conn,ids)
    # New isolated provenance records are the only permitted additions to tables
    # without a user_id. Compare their exact rows, and exclude just those PKs.
    for table,row in p['provenance_additions']:
        keys=schema[table]['pk'];clause=sql.SQL(' AND ').join(sql.SQL('{}=%s').format(sql.Identifier(k)) for k in keys)
        got=conn.execute(sql.SQL('SELECT to_jsonb(t) FROM {} t WHERE ').format(ident(table))+clause,tuple(row[k] for k in keys)).fetchone()
        if not got or transfer.canonical(got[0])!=transfer.canonical(row):raise transfer.TransferError('provenance_verification_failed')
    for table in PROVENANCE:
        additions=[r for t,r in p['provenance_additions'] if t==table]
        if not additions:continue
        pk=schema[table]['pk'];clauses=[];params=[]
        for r in additions:
            clauses.append(sql.SQL('(')+sql.SQL(' AND ').join(sql.SQL('{}=%s').format(sql.Identifier(k)) for k in pk)+sql.SQL(')'));params.extend(r[k] for k in pk)
        where=sql.SQL('NOT (')+sql.SQL(' OR ').join(clauses)+sql.SQL(')')
        q=sql.SQL("SELECT count(*),md5(COALESCE(string_agg(h,'' ORDER BY h),'')) FROM (SELECT md5(to_jsonb(t)::text) h FROM {} t WHERE {}) x").format(ident(table),where)
        state[table]=list(conn.execute(q,params).fetchone())
    if state!=p['protected']:raise transfer.TransferError('protected_data_changed')

def apply(path,confirmation):
    path=Path(path).resolve()
    if path.parent!= (ROOT/'.local_transfer').resolve() or path.is_symlink():raise transfer.TransferError('invalid_backup_path')
    p=json.loads(crypt(path.read_bytes(),False))
    if digest(p)!=confirmation:raise transfer.TransferError('plan_confirmation_mismatch')
    ids=transfer.participants(p['ids'])
    with local_configuration(),connect(connection_settings()) as conn:
        if p['target_binding']!=list(transfer.target_binding(__import__('connection_guard').validate_project())):raise transfer.TransferError('target_binding_changed')
        with conn.transaction():
            conn.execute("SET LOCAL lock_timeout='15s'");conn.execute("SET LOCAL statement_timeout='120s'")
            conn.execute('SET LOCAL row_security=off');conn.execute("SET LOCAL TIME ZONE 'UTC'")
            # Freeze writes during comparison and atomic replacement, including
            # shared dependencies. This does not modify any table definition.
            names=[t for t,_ in tables(conn)]
            conn.execute(sql.SQL('LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE').format(sql.SQL(',').join(ident(t) for t in names)))
            if selected_backup(conn,ids)!=p['backup'] or protected_state(conn,ids)!=p['protected'] or schema_digest(conn)!=p['schema_digest']:
                raise transfer.TransferError('destination_changed_since_backup')
            shared_changes(conn,p['rows'],p['target_schema'])
            for t in RESET:conn.execute(sql.SQL('DELETE FROM {} WHERE user_id=ANY(%s)').format(ident(t)),(ids,))
            # Reverse row dependency order handles revision chains and heads.
            for t,r in reversed(p['old_rows']):
                if t not in transfer.OWNER_TABLES or t=='app.participants':continue
                keys=p['target_schema'][t]['pk'];clause=sql.SQL(' AND ').join(sql.SQL('{}=%s').format(sql.Identifier(k)) for k in keys)
                conn.execute(sql.SQL('DELETE FROM {} WHERE ').format(ident(t))+clause,tuple(r[k] for k in keys))
            additions={(t,transfer.canonical(r)) for t,r in p['provenance_additions']}
            for t,r in p['rows']:
                if t=='app.participants':
                    cols=[k for k in r if k!='user_id'];assign=sql.SQL(',').join(sql.SQL('{}=x.{}').format(sql.Identifier(k),sql.Identifier(k)) for k in cols)
                    conn.execute(sql.SQL('UPDATE {} t SET {} FROM jsonb_populate_record(NULL::{},%s::jsonb) x WHERE t.user_id=x.user_id AND t.user_id=ANY(%s)').format(ident(t),assign,ident(t)),(transfer.canonical(r),ids))
                elif t in transfer.OWNER_TABLES or (t,transfer.canonical(r)) in additions:insert(conn,t,r)
            verify(conn,p)
        print(json.dumps(dict(status='refresh_committed',participants=ids,plan=confirmation)),flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--participant',action='append',required=True)
    parser.add_argument('--apply-backup');parser.add_argument('--confirm-plan')
    args=parser.parse_args();ids=transfer.participants(args.participant)
    if args.apply_backup:
        # Explicit command-line scope must match the encrypted plan.
        p=json.loads(crypt(Path(args.apply_backup).read_bytes(),False))
        if p['ids']!=ids:raise transfer.TransferError('participant_scope_mismatch')
        apply(args.apply_backup,args.confirm_plan)
    else:prepare(ids)
if __name__=='__main__':
    try:main()
    except Exception as e:
        print(json.dumps(dict(status='stopped_no_further_writes',error_type=type(e).__name__,code=str(e) if isinstance(e,transfer.TransferError) else 'redacted',relation=getattr(e,'relation',None),sqlstate=getattr(e,'sqlstate',None))),flush=True)
        raise SystemExit(1)
