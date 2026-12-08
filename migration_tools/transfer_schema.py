"""全対象のスキーマ互換性・型・制約検証。DDLは生成のみ。"""
import json
import re
from collections import defaultdict
from psycopg import sql

# SQL表現の無害な空白差を正規化する関数
def normalized(text):
    return re.sub(r"\s+"," ",str(text)).strip().rstrip(";")

# 同義の型名を正規化する関数
def type_name(value):
    value=normalized(value).lower().replace('"','').replace('pg_catalog.','')
    aliases={"int2":"smallint","int4":"integer","int8":"bigint","bool":"boolean","timestamptz":"timestamp with time zone","timestamp":"timestamp without time zone","varchar":"character varying"}
    timestamp=re.fullmatch(r"timestamp\(6\) (with|without) time zone",value)
    if timestamp:return "timestamp "+timestamp[1]+" time zone"
    vector=re.fullmatch(r"(?:extensions\.)?vector\((\d+)\)",value)
    if vector:return "extensions.vector("+vector[1]+")"
    return aliases.get(value,value)

# 値を失わない型の拡張だけを互換と判定する関数
def compatible_type(source,target):
    source,target=type_name(source),type_name(target)
    if source==target:return True
    integers=["smallint","integer","bigint"]
    if source in integers and target in integers:return integers.index(source)<=integers.index(target)
    if target=="text" and (source=="character varying" or re.fullmatch(r"character varying\(\d+\)",source)):return True
    left=re.fullmatch(r"character varying\((\d+)\)",source)
    right=re.fullmatch(r"character varying\((\d+)\)",target)
    return bool(left and ((right and int(left[1])<=int(right[1])) or target=="character varying"))

# カラム順序に依存しない外部キーを比較する関数
def fk_key(fk):
    parent,source,target=fk
    return parent,tuple(sorted(zip(source,target)))

# 全テーブルとビューの差異を一括して返す関数
def compare(source,target):
    errors=[];warnings=[]
    for table,old in source.items():
        new=target.get(table,{})
        if not new.get("columns"):
            errors.append(dict(table=table,kind="missing_table"));continue
        left={c[0]:c for c in old["columns"]};right={c[0]:c for c in new["columns"]}
        for name,col in left.items():
            if name not in right:errors.append(dict(table=table,column=name,kind="missing_column"));continue
            other=right[name]
            if not compatible_type(col[1],other[1]):errors.append(dict(table=table,column=name,kind="incompatible_type",source_type=col[1],target_type=other[1]))
            if other[3] or other[4]:errors.append(dict(table=table,column=name,kind="generated_column_not_supported"))
            if col[2]!=other[2]:warnings.append(dict(table=table,column=name,kind="nullability_changed_data_will_be_checked"))
        for name,col in right.items():
            if name not in left:
                if col[3] or col[4]:
                    errors.append(dict(table=table,column=name,kind="generated_column_not_supported"));continue
                if col[2] and not new.get("defaults",{}).get(name):errors.append(dict(table=table,column=name,kind="required_extra_column"))
                else:warnings.append(dict(table=table,column=name,kind="optional_extra_column"))
        if set(old.get("pk",[]))!=set(new.get("pk",[])):errors.append(dict(table=table,kind="primary_key_mismatch",source_columns=old.get("pk",[]),target_columns=new.get("pk",[])))
        previous={fk_key(fk) for fk in old.get("fks",[])};current={fk_key(fk) for fk in new.get("fks",[])}
        for fk in sorted(previous-current):errors.append(dict(table=table,kind="missing_foreign_key",parent=fk[0],columns=[p[0] for p in fk[1]]))
        for fk in sorted(current-previous):warnings.append(dict(table=table,kind="additional_foreign_key_data_will_be_checked",parent=fk[0]))
        for field in ("checks","indexes","foreign_key_definitions","foreign_key_rules"):
            a=old.get(field,[]);b=new.get(field,[])
            if a!=b:warnings.append(dict(table=table,kind=field+"_changed_data_will_be_checked",source_count=len(a),target_count=len(b)))
    old_views=source.get("app.participants",{}).get("view_definitions",{})
    new_views=target.get("app.participants",{}).get("view_definitions",{})
    for name,old in old_views.items():
        new=new_views.get(name)
        if not new:errors.append(dict(table=name,kind="missing_view"))
        elif old.get("security_invoker") and not new.get("security_invoker"):
            errors.append(dict(table=name,kind="view_security_mismatch"))
        elif normalized(old["definition"])!=normalized(new["definition"]):
            warnings.append(dict(table=name,kind="view_definition_changed_results_will_be_checked"))
    return dict(errors=errors,warnings=warnings,compatible=not errors)

# CHECK・インデックス・既定値・ビューをまとめて取得する関数
def enrich(conn,base,tables,views):
    from migration_tools.participant_transfer import catalog_text
    names=list(tables)
    defaults=conn.execute("""SELECT n.nspname||'.'||c.relname,a.attname,pg_get_expr(d.adbin,d.adrelid)
        FROM pg_attrdef d JOIN pg_class c ON c.oid=d.adrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=d.adnum
        WHERE n.nspname||'.'||c.relname=ANY(%s)""",(names,)).fetchall()
    checks=conn.execute("""SELECT n.nspname||'.'||c.relname,pg_get_expr(k.conbin,k.conrelid),k.conname,pg_get_constraintdef(k.oid)
        FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE k.contype='c' AND n.nspname||'.'||c.relname=ANY(%s) ORDER BY 1,2""",(names,)).fetchall()
    indexes=conn.execute("""SELECT n.nspname||'.'||c.relname,i.indisunique,i.indisprimary,i.indisvalid,
        ARRAY(SELECT pg_get_indexdef(i.indexrelid,positions.num,true) FROM generate_series(1,i.indnkeyatts::integer) AS positions(num)),
        pg_get_expr(i.indpred,i.indrelid),i.indnullsnotdistinct,pg_get_indexdef(i.indexrelid)
        FROM pg_index i JOIN pg_class c ON c.oid=i.indrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname||'.'||c.relname=ANY(%s) ORDER BY 1,i.indexrelid""",(names,)).fetchall()
    definitions=conn.execute("""SELECT n.nspname||'.'||c.relname,pg_get_viewdef(c.oid,true),
        COALESCE(c.reloptions @> ARRAY['security_invoker=true'],false),
        ARRAY(SELECT a.attname FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum)
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE c.relkind='v' AND n.nspname||'.'||c.relname=ANY(%s)""",(list(views),)).fetchall()
    defaults=catalog_text(defaults);checks=catalog_text(checks);indexes=catalog_text(indexes);definitions=catalog_text(definitions)
    fk_defs=conn.execute("""SELECT n.nspname||'.'||c.relname,pg_get_constraintdef(k.oid),pn.nspname||'.'||pr.relname,
        ARRAY(SELECT a.attname FROM unnest(k.conkey) WITH ORDINALITY z(num,pos) JOIN pg_attribute a ON a.attrelid=k.conrelid AND a.attnum=z.num ORDER BY z.pos),
        ARRAY(SELECT a.attname FROM unnest(k.confkey) WITH ORDINALITY z(num,pos) JOIN pg_attribute a ON a.attrelid=k.confrelid AND a.attnum=z.num ORDER BY z.pos),
        k.confmatchtype::text,k.confupdtype::text,k.confdeltype::text,k.condeferrable,k.condeferred
        FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        JOIN pg_class pr ON pr.oid=k.confrelid JOIN pg_namespace pn ON pn.oid=pr.relnamespace
        WHERE k.contype='f' AND n.nspname||'.'||c.relname=ANY(%s) ORDER BY 1,2""",(names,)).fetchall()
    fk_defs=catalog_text(fk_defs)
    for meta in base.values():meta.update(defaults={},checks=[],indexes=[],check_definitions=[],foreign_key_definitions=[],foreign_key_rules=[])
    for table,definition,parent,src,dst,match,update,delete,deferrable,deferred in fk_defs:
        base[table]["foreign_key_definitions"].append(definition)
        base[table]["foreign_key_rules"].append(dict(parent=parent,source=src,target=dst,match=match,update=update,delete=delete,deferrable=deferrable,deferred=deferred))
    for table,name,expression in defaults:base[table]["defaults"][name]=expression
    for table,expression,name,definition in checks:
        base[table]["checks"].append(expression);base[table]["check_definitions"].append((name,definition))
    for table,unique,primary,valid,expressions,predicate,nulls_equal,definition in indexes:
        base[table]["indexes"].append(dict(unique=unique,primary=primary,valid=valid,expressions=expressions,predicate=predicate,nulls_equal=nulls_equal,definition=definition))
    base["app.participants"]["view_definitions"]={name:dict(definition=definition,security_invoker=security,columns=columns) for name,definition,security,columns in definitions}
    return base

# 列名を指定して型変換するSELECTを組み立てる関数
def typed_select(table,meta,keys):
    expressions=[]
    for column in meta["columns"]:
        name=column[0]
        if name in keys or name not in meta.get("defaults",{}):expression=sql.Identifier("x",name)
        else:expression=sql.SQL(meta["defaults"][name])
        expressions.append(expression+sql.SQL(" AS ")+sql.Identifier(name))
    return sql.SQL("SELECT {} FROM jsonb_populate_recordset(NULL::{},%s::jsonb) x").format(sql.SQL(",").join(expressions),sql.Identifier(*table.split(".")))

# 型変換・NOT NULL・CHECK・追加UNIQUEを読取専用で事前検証する関数
def validate_data(conn,rows,target,emit=lambda **kw:None):
    grouped=defaultdict(list)
    for table,row in rows:grouped[table].append(row)
    errors=[]
    for table,records in grouped.items():
        meta=target[table]
        if not meta["columns"]:continue
        terms=[]
        for name,kind,notnull,*rest in meta["columns"]:
            if notnull:terms.append(("not_null",sql.SQL("{} IS NULL").format(sql.Identifier(name))))
        for expression in meta.get("checks",[]):terms.append(("check",sql.SQL("({}) IS FALSE").format(sql.SQL(expression))))
        for start in range(0,len(records),250):
            batch=records[start:start+250]
            query=typed_select(table,meta,set(batch[0]))
            predicates=sql.SQL(",").join(sql.SQL("count(*) FILTER(WHERE {})").format(expr) for _,expr in terms) if terms else sql.SQL("count(*)")
            try:
                with conn.transaction():
                    values=conn.execute(sql.SQL("SELECT {} FROM ({}) t").format(predicates,query),(json.dumps(batch,ensure_ascii=False),)).fetchone()
                    for (kind,_),count in zip(terms,values):
                        if count:errors.append(dict(table=table,kind=kind,count=int(count)))
            except Exception as exc:
                state=getattr(exc,"sqlstate",None)
                errors.append(dict(table=table,kind="type_or_check_evaluation_failed",sqlstate=state if isinstance(state,str) and re.fullmatch(r"[0-9A-Z]{5}",state) else None))
        for index in meta.get("indexes",[]):
            if not index["unique"]:continue
            if not index["valid"]:errors.append(dict(table=table,kind="invalid_unique_index"));continue
            expr=[sql.SQL(e) for e in index["expressions"]]
            where=sql.SQL(index["predicate"] or "true")
            if not index["nulls_equal"]:where+=sql.SQL(" AND ")+sql.SQL(" AND ").join(sql.SQL("({}) IS NOT NULL").format(e) for e in expr)
            try:
                with conn.transaction():
                    # UNIQUE判定に不要な大きなベクトルは再送しない。型検証では既に全量を検査済み。
                    needs_vector=bool(re.search(r"\bembedding\b"," ".join(index["expressions"])+" "+(index["predicate"] or "")))
                    payload=records if needs_vector else [{k:v for k,v in row.items() if k!="embedding"} for row in records]
                    query=sql.SQL("SELECT EXISTS(SELECT 1 FROM ({}) t WHERE {} GROUP BY {} HAVING count(*)>1)").format(typed_select(table,meta,set(payload[0])),where,sql.SQL(",").join(expr))
                    if conn.execute(query,(json.dumps(payload,ensure_ascii=False),)).fetchone()[0]:errors.append(dict(table=table,kind="duplicate_unique_key"))
            except Exception:
                errors.append(dict(table=table,kind="unique_evaluation_failed"))
        emit(event="transfer_progress",phase="preflight",table=table,count=len(records))
    return errors

# 収集済みデータのPK・NULL・参照整合性を一括検証する関数
def validate_references(rows,schema):
    errors=[];seen=set();lookup={}
    for table,row in rows:
        keys=schema[table]["pk"]
        values=tuple(json.dumps(row.get(k),sort_keys=True) for k in keys)
        if any(row.get(k) is None for k in keys):errors.append(dict(table=table,kind="null_primary_key"))
        if (table,values) in seen:errors.append(dict(table=table,kind="duplicate_primary_key"))
        seen.add((table,values))
    for table,meta in schema.items():
        for parent,src,dst in meta.get("fks",[]):
            if parent not in schema:
                errors.append(dict(table=table,kind="excluded_foreign_key_dependency"));continue
            key=(parent,tuple(dst))
            if key not in lookup:lookup[key]={tuple(json.dumps(row.get(k),sort_keys=True) for k in dst) for t,row in rows if t==parent}
    for table,row in rows:
        for parent,src,dst in schema[table].get("fks",[]):
            nulls=[row.get(k) is None for k in src]
            if any(nulls):
                prefix="FOREIGN KEY("+",".join(src)+")"
                full=any(normalized(definition).replace('"','').replace(" ","").startswith(prefix.replace(" ","")) and "MATCH FULL" in definition for definition in schema[table].get("foreign_key_definitions",[]))
                if full and not all(nulls):errors.append(dict(table=table,kind="partial_null_match_full_foreign_key",parent=parent))
                continue
            values=tuple(json.dumps(row.get(k),sort_keys=True) for k in src)
            if values not in lookup.get((parent,tuple(dst)),set()):errors.append(dict(table=table,kind="missing_foreign_key_parent",parent=parent))
    return errors

# 既存の索引名と衝突しない補完用索引DDLを作る関数
def index_statement(definition):
    import hashlib
    prefix="CREATE UNIQUE INDEX " if definition.startswith("CREATE UNIQUE INDEX ") else "CREATE INDEX "
    if not definition.startswith(prefix) or " ON " not in definition:raise ValueError("unsupported_index_definition")
    tail=definition.split(" ON ",1)[1]
    name="transfer_"+hashlib.sha256(definition.encode()).hexdigest()[:20]
    return prefix+'"'+name+'" ON '+tail+";"

# 不足定義だけを追加するSQLを生成し破壊的な型変更は行わない関数
def repair_sql(source,target,report):
    missing={x["table"] for x in report["errors"] if x["kind"]=="missing_table"}
    statements=["-- 新DB専用。自動適用しない。内容確認後だけSQL Editorで実行。","BEGIN;"]
    quote=lambda name:'"'+name.replace('"','""')+'"'
    relation=lambda name:'.'.join(quote(n) for n in name.split('.'))
    for table in sorted(missing):
        fields=[]
        for name,kind,notnull,generated,identity in source[table]["columns"]:
            if generated or identity:continue
            value=quote(name)+" "+kind
            default=source[table].get("defaults",{}).get(name)
            if default:value+=" DEFAULT "+default
            if notnull:value+=" NOT NULL"
            fields.append(value)
        statements.append("CREATE TABLE "+relation(table)+" ("+", ".join(fields)+");")
        statements.append("ALTER TABLE "+relation(table)+" ENABLE ROW LEVEL SECURITY;")
        statements.append("REVOKE ALL ON "+relation(table)+" FROM PUBLIC, anon, authenticated;")
    for difference in report["errors"]:
        table=difference["table"];kind=difference["kind"]
        if kind=="missing_column":
            name=difference["column"];col=next(c for c in source[table]["columns"] if c[0]==name)
            definition=quote(name)+" "+col[1]
            if source[table].get("defaults",{}).get(name):definition+=" DEFAULT "+source[table]["defaults"][name]
            if col[2]:definition+=" NOT NULL"
            statements.append("ALTER TABLE "+relation(table)+" ADD COLUMN "+definition+";")
    # 参照先のPK/UNIQUEを全て作成してから、FKを追加する。
    for table in sorted(source):
        if table in missing or any(x["table"]==table and x["kind"]=="primary_key_mismatch" and not target.get(table,{}).get("pk") for x in report["errors"]):
            statements.append("ALTER TABLE "+relation(table)+" ADD PRIMARY KEY ("+", ".join(quote(k) for k in source[table]["pk"])+");")
        target_unique={(tuple(i["expressions"]),i.get("predicate"),i.get("nulls_equal",False)) for i in target.get(table,{}).get("indexes",[]) if i["unique"]}
        for index in source[table].get("indexes",[]):
            key=(tuple(index["expressions"]),index.get("predicate"),index.get("nulls_equal",False))
            if not index["primary"] and index["unique"] and (table in missing or key not in target_unique):
                statements.append(index_statement(index["definition"]))
    for table in sorted(source):
        for parent,src,dst in source[table].get("fks",[]):
            if table in missing or fk_key((parent,src,dst)) not in {fk_key(f) for f in target.get(table,{}).get("fks",[])}:
                statement="ALTER TABLE "+relation(table)+" ADD FOREIGN KEY ("+", ".join(map(quote,src))+") REFERENCES "+relation(parent)+" ("+", ".join(map(quote,dst))+")"
                rule=next((r for r in source[table].get("foreign_key_rules",[]) if fk_key((r["parent"],r["source"],r["target"]))==fk_key((parent,src,dst))),None)
                if rule:
                    actions={"a":"NO ACTION","r":"RESTRICT","c":"CASCADE","n":"SET NULL","d":"SET DEFAULT"}
                    statement+=" MATCH "+{"s":"SIMPLE","f":"FULL","p":"PARTIAL"}[rule["match"]]
                    statement+=" ON UPDATE "+actions[rule["update"]]+" ON DELETE "+actions[rule["delete"]]
                    if rule["deferrable"]:statement+=" DEFERRABLE INITIALLY "+("DEFERRED" if rule["deferred"] else "IMMEDIATE")
                statements.append(statement+";")
        if table in missing:
            for _,definition in source[table].get("check_definitions",[]):statements.append("ALTER TABLE "+relation(table)+" ADD "+definition+";")
            for index in source[table].get("indexes",[]):
                if not index["primary"] and not index["unique"]:statements.append(index_statement(index["definition"]))
    for name in ("app.current_corrections","app.current_individual_values","app.current_common_values","rag.pgvector_searchable"):
        structural=any(x["kind"] in ("missing_table","missing_column") for x in report["errors"])
        if structural or any(x["table"]==name and x["kind"] in ("missing_view","view_security_mismatch") for x in report["errors"]):
            view=source.get("app.participants",{}).get("view_definitions",{}).get(name)
            if view:
                definition=view["definition"].rstrip(";")
                existing=target.get("app.participants",{}).get("view_definitions",{}).get(name,{})
                old_columns=existing.get("columns",[]);new_columns=view.get("columns",[])
                if old_columns and new_columns:
                    if set(old_columns)-set(new_columns):
                        statements.append("-- MANUAL REVIEW REQUIRED: extra target view columns in "+name)
                        continue
                    columns=old_columns+[c for c in new_columns if c not in old_columns]
                    definition="SELECT "+", ".join(quote(c) for c in columns)+" FROM ("+definition+") source_view"
                statements.append("CREATE OR REPLACE VIEW "+relation(name)+" WITH(security_invoker=true) AS "+definition+";")
    statements.append("COMMIT;")
    return "\n".join(statements)+"\n" if len(statements)>3 else None
