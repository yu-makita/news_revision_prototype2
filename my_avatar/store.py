"""Owner-scoped storage. Existing guarded connection is the only DB entry point."""
from performance_metrics import timed
import json
import uuid
from contextlib import contextmanager
from .domain import VALUES, calculate, fingerprint


class AvatarStore:
    def __init__(self, database=None):
        from postgres_storage import PostgresDatabase
        self.db = database or PostgresDatabase()

    def owner(self, uid, write=False):
        from access_control import require_owner, in_web_session, actor
        require_owner(uid, write=write)
        # Never accept the legacy shared-persona permission in this application.
        if not uid or (in_web_session() and actor() != uid):
            raise PermissionError('本人のデータのみ利用できます。')

    @contextmanager
    def exclusive(self, uid):
        self.owner(uid, True)
        key = int(fingerprint(['my-avatar', uid])[:15], 16)
        with self.db.connection() as conn:
            acquired = conn.execute('SELECT pg_try_advisory_lock(%s)', (key,)).fetchone()[0]
            if not acquired:
                raise RuntimeError('処理中です。少し待って再試行してください。')
            try:
                yield
            finally:
                conn.execute('SELECT pg_advisory_unlock(%s)', (key,))

    def profiles(self, uid):
        self.owner(uid)
        with self.db.connection() as conn:
            return [r[0] for r in conn.execute('SELECT payload FROM app.avatar_value_profiles WHERE user_id=%s ORDER BY value_type', (uid,)).fetchall()]

    def evidence(self, uid):
        self.owner(uid)
        with self.db.connection() as conn:
            rows=[r[0] for r in conn.execute('SELECT payload FROM app.avatar_evidence WHERE user_id=%s ORDER BY source_id', (uid,)).fetchall()]
        invalid=self.invalidated(uid)
        return [r for r in rows if r['source_id'] not in invalid]

    def workspace_rows(self,uid):
        if hasattr(self,'workspace_repo'):return self.workspace_repo.all(uid)
        from .workspace import WorkspaceRepo
        return WorkspaceRepo(self).all(uid)

    def invalidated(self,uid,root=None):
        self.owner(uid)
        if root:
            from .workspace import WorkspaceRepo
            repo=getattr(self,'workspace_repo',None) or WorkspaceRepo(self)
            return set((repo.get(uid,root) or {}).get('superseded',[]))
        return {sid for row in self.workspace_rows(uid) for sid in row.get('superseded',[])}

    def feedback_sources(self,uid):
        self.owner(uid)
        return [dict(source_id=e['source_id'],origin_id=e['source_id'],text=e.get('learning_route',{}).get('person_text',e['text']),reason='' if e.get('learning_route') else e['reason'],confirmed=True,feedback_kind=e['kind'])
                for row in self.workspace_rows(uid) for e in row['feedback'] if e['state']=='confirmed' and e.get('learning_route',{}).get('person_model',True) and (row.get('study_mode')!='onishi' or e.get('learning_route',{}).get('person_model') is True)]

    def learning_history(self,uid):
        self.owner(uid)
        with self.db.connection() as conn:
            rows=conn.execute('''SELECT u.source_id,u.value_type,u.before_payload,u.after_payload,u.created_at,u.metadata,e.payload
                FROM app.avatar_value_updates u LEFT JOIN app.avatar_evidence e ON e.user_id=u.user_id AND e.source_id=u.source_id
                WHERE u.user_id=%s ORDER BY u.created_at,u.source_id,u.value_type''',(uid,)).fetchall()
        labels={e['source_id']:dict(kind=e['kind'],text=e['text'],message_id=e['message_id'],state=e['state'],confirmation_id=e.get('batch_id'),confirmed_at=e.get('confirmed_at')) for row in self.workspace_rows(uid) for e in row['feedback']}
        for r in self.corrections(uid):labels.setdefault('avatar:'+r['id'],dict(kind='correction',text=r['text'],message_id=f"{r['conversation_id']}:{r['turn_index']}"))
        for r in self.legacy_sources(uid):labels.setdefault(r['source_id'],dict(kind='legacy',text=r['text']))
        invalid=self.invalidated(uid)
        from .value_report import value_report
        return [dict(source_id=r[0],value=r[1],before=r[2],after=r[3],created_at=str(r[4]),evidence=labels.get(r[0],dict(kind='legacy',text='以前に保存された学習根拠')),active=r[0] not in invalid,
                     report=value_report(r[1],r[2],r[3],r[5],r[6])) for r in rows]

    def learn(self, uid, evidence, config, metadata):
        self.owner(uid, True)
        if evidence.get('confirmed') is not True or not evidence.get('text', '').strip():
            raise ValueError('本人の確定原文が必要です。')
        with self.db.transaction() as conn:
            # Per-user transaction lock also protects calls outside a worker session.
            conn.execute('SELECT pg_advisory_xact_lock(%s)', (int(fingerprint(['avatar-learning', uid])[:15], 16),))
            inserted = conn.execute('''INSERT INTO app.avatar_evidence(user_id,source_id,origin_id,payload)
                VALUES(%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING RETURNING source_id''',
                (uid, evidence['source_id'], evidence.get('origin_id') or evidence['source_id'], json.dumps(evidence, ensure_ascii=False))).fetchone()
            if not inserted:
                return False
            rows = self.evidence(uid)
            previous = {p['value']: p for p in self.profiles(uid)}
            for value in VALUES:
                after = calculate(rows, value, previous.get(value, {}).get('prior', 0), config,explain=True)
                conn.execute('''INSERT INTO app.avatar_value_profiles(user_id,value_type,payload) VALUES(%s,%s,%s::jsonb)
                    ON CONFLICT(user_id,value_type) DO UPDATE SET payload=EXCLUDED.payload,updated_at=now()''', (uid, value, json.dumps(after, ensure_ascii=False)))
                conn.execute('''INSERT INTO app.avatar_value_updates(user_id,source_id,value_type,before_payload,after_payload,metadata)
                    VALUES(%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb)''',
                    (uid, evidence['source_id'], value, json.dumps(previous.get(value)), json.dumps(after, ensure_ascii=False), json.dumps(metadata)))
        return True

    @timed('avatar.initialize')
    def initialize(self, uid, config):
        self.owner(uid, True)
        # Big Five is too weak for a fixed crosswalk: explicit neutral prior.
        with self.db.transaction() as conn:
            rows=[dict(value=value,payload=calculate([],value,config=config)) for value in VALUES]
            conn.execute('''INSERT INTO app.avatar_value_profiles(user_id,value_type,payload)
                SELECT %s, entry->>'value', entry->'payload' FROM jsonb_array_elements(%s::jsonb) AS entry
                ON CONFLICT DO NOTHING''', (uid,json.dumps(rows,ensure_ascii=False)))

    def conversations(self, uid, limit=60):
        self.owner(uid)
        with self.db.connection() as conn:
            rows = conn.execute('''SELECT conversation_id::text,payload,created_at,persona_snapshot,daily_date
                FROM app.avatar_conversations WHERE user_id=%s ORDER BY created_at DESC LIMIT %s''', (uid, limit)).fetchall()
        return [dict(id=r[0], **r[1], created_at=r[2].isoformat(), persona_snapshot=r[3], daily_date=str(r[4]) if r[4] else None) for r in rows]

    def conversation(self, uid, cid):
        self.owner(uid)
        with self.db.connection() as conn:
            r = conn.execute('''SELECT payload,created_at,persona_snapshot,daily_date FROM app.avatar_conversations
                WHERE user_id=%s AND conversation_id=%s''', (uid, cid)).fetchone()
        if not r:
            raise ValueError('対話が見つかりません。')
        return dict(id=str(cid), **r[0], created_at=r[1].isoformat(), persona_snapshot=r[2], daily_date=str(r[3]) if r[3] else None)

    def daily(self, uid, day):
        self.owner(uid)
        with self.db.connection() as conn:
            row = conn.execute("SELECT conversation_id::text FROM app.avatar_conversations WHERE user_id=%s AND daily_date=%s AND mode='daily'", (uid, day)).fetchone()
        return self.conversation(uid, row[0]) if row else None

    def generated(self, uid, generation_key):
        self.owner(uid)
        with self.db.connection() as conn:
            row=conn.execute('SELECT conversation_id::text FROM app.avatar_conversations WHERE user_id=%s AND generation_key=%s',
                             (uid,generation_key)).fetchone()
        return self.conversation(uid,row[0]) if row else None

    def recent_growth_topics(self,uid,value):
        self.owner(uid)
        with self.db.connection() as conn:
            return [r[0] for r in conn.execute("""SELECT payload->>'conversation_title'
                FROM app.avatar_conversations WHERE user_id=%s AND mode='growth' AND target_value=%s
                ORDER BY created_at DESC,conversation_id DESC LIMIT 5""",(uid,value)).fetchall()]

    def latest_user_growth(self,uid,value):
        self.owner(uid)
        with self.db.connection() as conn:
            row=conn.execute("""SELECT conversation_id::text FROM app.avatar_conversations
                WHERE user_id=%s AND mode='growth' AND target_value=%s AND generation_key LIKE 'user-growth:%%'
                ORDER BY created_at DESC,conversation_id DESC LIMIT 1""",(uid,value)).fetchone()
        return self.conversation(uid,row[0]) if row else None

    @timed('avatar.save_conversation')
    def save_conversation(self, uid, payload, snapshot, day=None, generation_key=None):
        self.owner(uid, True)
        cid = str(uuid.uuid4())
        with self.db.transaction() as conn:
            if generation_key is not None:
                row=conn.execute('''INSERT INTO app.avatar_conversations(user_id,conversation_id,mode,daily_date,target_value,payload,persona_snapshot,generation_key)
                    VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s) ON CONFLICT DO NOTHING RETURNING conversation_id''',
                    (uid,cid,payload['conversation_mode'],day,payload['target_value_type'],json.dumps(payload,ensure_ascii=False),
                     json.dumps(snapshot,ensure_ascii=False,default=str),generation_key)).fetchone()
                if row:
                    return self.conversation(uid,cid)
                return self.generated(uid,generation_key) or self.daily(uid,day)
            row = conn.execute('''INSERT INTO app.avatar_conversations(user_id,conversation_id,mode,daily_date,target_value,payload,persona_snapshot)
                VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb) ON CONFLICT DO NOTHING RETURNING conversation_id''',
                (uid, cid, payload['conversation_mode'], day, payload['target_value_type'], json.dumps(payload, ensure_ascii=False), json.dumps(snapshot, ensure_ascii=False, default=str))).fetchone()
        if row:
            return self.conversation(uid, cid)
        return self.daily(uid, day)

    def corrections(self, uid, cid=None):
        self.owner(uid)
        query = '''SELECT c.correction_id::text,c.conversation_id::text,c.turn_index,c.text_content,c.reason,c.created_at,
            j.status,j.result FROM app.avatar_corrections c LEFT JOIN private.avatar_jobs j
            ON j.user_id=c.user_id AND j.request_key=c.correction_id::text AND j.kind='analysis' WHERE c.user_id=%s'''
        params = [uid]
        if cid:
            query += ' AND c.conversation_id=%s'
            params.append(cid)
        with self.db.connection() as conn:
            rows = conn.execute(query + ' ORDER BY c.created_at', params).fetchall()
        invalid=self.invalidated(uid,cid)
        return [dict(dict(zip(('id','conversation_id','turn_index','text','reason','created_at','status','analysis'),r)),active=('avatar:'+str(r[0])) not in invalid) for r in rows]

    def updates(self, uid, correction_id):
        self.owner(uid)
        with self.db.connection() as conn:
            rows=conn.execute('''SELECT value_type,before_payload,after_payload,metadata,created_at
                FROM app.avatar_value_updates WHERE user_id=%s AND source_id=%s ORDER BY value_type''',
                (uid,'avatar:'+correction_id)).fetchall()
        return [dict(zip(('value','before','after','metadata','created_at'),r)) for r in rows]

    def save_correction(self, uid, cid, turn, text, reason, request_id):
        self.owner(uid, True)
        conversation = self.conversation(uid, cid)
        if type(turn) is not int or turn not in (1, 3, 5) or conversation['messages'][turn]['speaker'] != 'avatar' or not text.strip():
            raise ValueError('分身AIの発言に訂正文を入力してください。')
        request_id = str(uuid.UUID(request_id))
        with self.db.transaction() as conn:
            row = conn.execute('''INSERT INTO app.avatar_corrections(user_id,correction_id,conversation_id,turn_index,text_content,reason)
                VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING correction_id''',
                (uid, request_id, cid, turn, text.strip(), reason.strip())).fetchone()
            if not row:
                existing = conn.execute('''SELECT conversation_id::text,turn_index,text_content,reason FROM app.avatar_corrections
                    WHERE user_id=%s AND correction_id=%s''', (uid, request_id)).fetchone()
                if existing != (str(cid), turn, text.strip(), reason.strip()):
                    raise ValueError('保存要求IDが別の訂正に使用されています。')
            for kind in ('analysis', 'rag'):
                conn.execute('''INSERT INTO private.avatar_jobs(user_id,kind,request_key) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING''', (uid, kind, request_id))
        return request_id

    def job(self, uid, kind, key, status, result=None):
        self.owner(uid, True)
        with self.db.transaction() as conn:
            conn.execute('''INSERT INTO private.avatar_jobs(user_id,kind,request_key,status,attempts,result,error_code)
                VALUES(%s,%s,%s,%s,1,%s::jsonb,%s) ON CONFLICT(user_id,kind,request_key) DO UPDATE
                SET status=EXCLUDED.status,updated_at=now(),result=COALESCE(EXCLUDED.result,private.avatar_jobs.result),
                attempts=private.avatar_jobs.attempts + CASE WHEN EXCLUDED.status='running' THEN 1 ELSE 0 END,
                error_code=EXCLUDED.error_code''', (uid, kind, key, status, json.dumps(result, ensure_ascii=False) if result is not None else None, 'processing_failed' if status == 'failed' else None))

    def jobs(self, uid):
        self.owner(uid)
        with self.db.connection() as conn:
            return [dict(zip(('kind','key','status','attempts','result'), r)) for r in conn.execute(
                'SELECT kind,request_key,status,attempts,result FROM private.avatar_jobs WHERE user_id=%s', (uid,)).fetchall()]

    def legacy_sources(self, uid):
        """Only user-confirmed current originals; no generated utterances or browsing signals."""
        self.owner(uid)
        from value_store import ValueStore
        from correction_types import effective_corrections
        store = ValueStore(self.db)
        current = effective_corrections(store, uid)
        result, origins = [], set()
        for cid, r in current.items():
            if r.get('input_kind') == 'instruction':
                continue
            text = r.get('user_corrected_text') or r.get('user_final_opinion')
            if not text or not (str(r.get('has_user_correction', '')).lower() in ('true', '1') or r.get('user_final_opinion')):
                continue
            origins.add(cid)
            result.append(dict(source_id='legacy:' + cid, origin_id='legacy:' + cid, text=text,
                               reason=r.get('user_reason', ''), context=r.get('context_text', ''), confirmed=True))
        for r in self.confirmed_values(uid):
            if r.get('correction_id') in origins or r.get('confirmation_status') not in ('confirmed', 'confirmed_user_text'):
                continue
            if not r.get('value_text'):
                continue
            origin = 'legacy:' + (r.get('correction_id') or r['individual_value_id'])
            result.append(dict(source_id='individual:' + r['individual_value_id'], origin_id=origin,
                               text=r['value_text'], reason='', context=r.get('context_text', ''), confirmed=True))
        # Legacy news-only confirmed originals may predate correction_evidence.
        for r in self.db.records('corrections', uid):
            cid = r['correction_id']
            text = r.get('user_final_opinion') or r.get('correction_text')
            if cid not in origins and text:
                result.append(dict(source_id='legacy:' + cid, origin_id='legacy:' + cid, text=text,
                                   reason=r.get('user_final_difference_reason', ''), context=r.get('news_id', ''), confirmed=True))
        return result

    def confirmed_values(self, uid):
        self.owner(uid)
        # Existing view checks original confirmation AND current correction revision.
        return self.db.current_values(uid)
