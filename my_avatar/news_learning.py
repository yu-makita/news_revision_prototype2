"""Read persisted news learning results without starting learning or inferring scores."""
from access_control import require_owner
import math
from types import SimpleNamespace


def score_changes(rows):
    changes=[]
    for value,before,after in rows:
        old=(before or {}).get('score');new=(after or {}).get('score')
        if any(type(n) not in (int,float) or not math.isfinite(n) for n in (old,new)) or old==new:
            continue
        changes.append(dict(value=value,before=old,after=new,delta=round(new-old,2)))
    return changes


def result(db, uid, cid):
    require_owner(uid)
    from correction_types import effective_corrections
    cache={}
    def rows(name,owner):
        if name not in cache:cache[name]=db.records(name,owner)
        return cache[name]
    record = effective_corrections(SimpleNamespace(rows=rows),uid).get(cid)
    if not record:
        return dict(status='unknown', rag_status='unknown', individual_values=[], score_changes=[],
                    score_note='この回答の学習完了記録は確認できません。')
    projection=next((r for r in cache['correction_revisions'] if r['revision_id']==record['revision_id']),record)
    sync_status=projection.get('pinecone_sync_status','unknown')
    with db.connection() as conn:
        jobs = conn.execute('''SELECT kind,status FROM private.correction_jobs
            WHERE user_id=%s AND correction_id=%s AND revision_id=%s''',
            (uid, cid, record['revision_id'])).fetchall()
        updates=conn.execute("""SELECT u.value_type,u.before_payload,u.after_payload
            FROM app.avatar_value_updates u JOIN app.avatar_evidence e
            ON e.user_id=u.user_id AND e.source_id=u.source_id
            WHERE u.user_id=%s AND u.source_id=%s AND e.payload->>'text'=%s
            AND COALESCE(e.payload->>'reason','')=%s""",
            (uid,'legacy:'+cid,record.get('user_corrected_text') or record.get('user_final_opinion',''),record.get('user_reason',''))).fetchall()

    values = [r for r in db.current_values(uid) if r['correction_id']==cid]
    states = [r[1] for r in jobs]
    status = ('failed' if any(s in ('dead', 'retry') for s in states) else
              'pending' if any(s != 'succeeded' for s in states) else 'completed' if states else
              {'synced':'completed','failed':'failed','pending':'pending'}.get(sync_status,'unknown'))
    confirmed = [r for r in values if r.get('correction_revision_id') == record['revision_id']
                 and r.get('confirmation_status') in ('confirmed', 'confirmed_user_text')]
    return dict(status=status, rag_status=next((s for k,s in jobs if k=='rag_sync'), sync_status),
                individual_values=[dict(text=r['value_text'], rating=r.get('user_rating','')) for r in confirmed],
                score_changes=score_changes(updates), score_note='ニュースの評価は個別の判断傾向として保存されます。Schwartzの10価値観スコアを直接更新する処理はありません。別途取り込み済みのスコア履歴がある場合のみ、その実測差分を表示します。')
