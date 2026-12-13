"""PWA sessions, administrator targets and durable generation requests."""
import hashlib
import json
import secrets
import uuid
from datetime import datetime, timezone
from access_control import require_admin, require_owner
from postgres_storage import PostgresDatabase


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


class PwaRepository:
    def __init__(self,database=None):
        self.db=database or PostgresDatabase()

    def allow_login(self,key):
        with self.db.transaction() as conn:
            row=conn.execute('''INSERT INTO private.avatar_api_login_attempts(bucket_key,attempts) VALUES(%s,1)
                ON CONFLICT(bucket_key) DO UPDATE SET
                attempts=CASE WHEN private.avatar_api_login_attempts.started_at<now()-interval '15 minutes' THEN 1 ELSE private.avatar_api_login_attempts.attempts+1 END,
                started_at=CASE WHEN private.avatar_api_login_attempts.started_at<now()-interval '15 minutes' THEN now() ELSE private.avatar_api_login_attempts.started_at END
                RETURNING attempts''',(token_hash(key),)).fetchone()
        return row[0]<=20

    def create_session(self,uid,admin=False):
        token=secrets.token_urlsafe(32)
        with self.db.transaction() as conn:
            conn.execute('''INSERT INTO private.avatar_api_sessions(token_hash,user_id,is_admin,expires_at)
                VALUES(%s,%s,%s,now()+interval '12 hours')''',(token_hash(token),uid,admin))
        return token

    def session(self,token):
        if not token or len(token)>128:return None
        with self.db.connection() as conn:
            row=conn.execute('''SELECT user_id,is_admin FROM private.avatar_api_sessions
                WHERE token_hash=%s AND expires_at>now()''',(token_hash(token),)).fetchone()
        return dict(user_id=row[0],admin=row[1]) if row else None

    def logout(self,token):
        with self.db.transaction() as conn:
            conn.execute('DELETE FROM private.avatar_api_sessions WHERE token_hash=%s',(token_hash(token),))

    def roster(self):
        require_admin()
        with self.db.connection() as conn:
            rows=conn.execute('''SELECT p.user_id,p.display_name,COALESCE(t.enabled,false),COALESCE(to_jsonb(t)->>'dialogue_mode','normal')
                FROM app.participants p LEFT JOIN private.avatar_daily_targets t USING(user_id) ORDER BY p.user_id''').fetchall()
        return [dict(user_id=r[0],display_name=r[1],enabled=r[2],dialogue_mode=r[3]) for r in rows]

    def targets(self):
        require_admin()
        with self.db.connection() as conn:
            return [r[0] for r in conn.execute('SELECT user_id FROM private.avatar_daily_targets WHERE enabled ORDER BY user_id').fetchall()]

    def dialogue_mode(self,uid):
        require_admin()
        with self.db.connection() as conn:
            row=conn.execute("SELECT CASE WHEN enabled THEN COALESCE(to_jsonb(t)->>'dialogue_mode','normal') ELSE 'normal' END FROM private.avatar_daily_targets t WHERE user_id=%s",(uid,)).fetchone()
        return row[0] if row else 'normal'

    def set_targets(self,ids,modes=None):
        require_admin()
        modes=modes or {}
        if not set(modes)<=set(ids) or any(v not in ('normal','onishi') for v in modes.values()):raise ValueError('対話モードを確認してください。')
        with self.db.transaction() as conn:
            supports=conn.execute("SELECT EXISTS(SELECT 1 FROM pg_attribute WHERE attrelid='private.avatar_daily_targets'::regclass AND attname='dialogue_mode' AND NOT attisdropped)").fetchone()[0]
            if not supports and 'onishi' in modes.values():
                from .tacit import TacitMigrationRequired
                raise TacitMigrationRequired('大西コルクモードを使うには、管理者によるSQL019の適用が必要です。')
            conn.execute('SELECT pg_advisory_xact_lock(724190899)')
            found={r[0] for r in conn.execute('SELECT user_id FROM app.participants WHERE user_id=ANY(%s)',(ids,)).fetchall()}
            if found!=set(ids):raise ValueError('対象ユーザーが見つかりません。')
            conn.execute('UPDATE private.avatar_daily_targets SET enabled=false,updated_at=now() WHERE enabled AND NOT(user_id=ANY(%s))',(ids,))
            for uid in ids:
                conn.execute('''INSERT INTO private.avatar_daily_targets(user_id,enabled) VALUES(%s,true)
                    ON CONFLICT(user_id) DO UPDATE SET enabled=true,updated_at=now()''',(uid,))
                if supports:conn.execute('UPDATE private.avatar_daily_targets SET dialogue_mode=%s WHERE user_id=%s',(modes.get(uid,'normal'),uid))

    def slots(self,uid,day):
        require_owner(uid)
        with self.db.connection() as conn:
            rows=conn.execute('SELECT slot,conversation_id::text FROM app.avatar_daily_slots WHERE user_id=%s AND target_day=%s ORDER BY slot',(uid,day)).fetchall()
        return dict(rows)

    def month_slots(self,uid,start,end):
        require_owner(uid)
        with self.db.connection() as conn:
            return conn.execute('SELECT target_day,slot,conversation_id::text FROM app.avatar_daily_slots WHERE user_id=%s AND target_day>=%s AND target_day<%s ORDER BY target_day,slot',(uid,start,end)).fetchall()

    def daily_assignments(self,uid,ids):
        require_owner(uid)
        with self.db.connection() as conn:
            return dict(conn.execute('SELECT conversation_id::text,target_day FROM app.avatar_daily_slots WHERE user_id=%s AND conversation_id=ANY(%s::uuid[])',(uid,ids)).fetchall())

    def link_slot(self,uid,day,slot,cid):
        require_owner(uid,write=True)
        with self.db.transaction() as conn:
            conn.execute('''INSERT INTO app.avatar_daily_slots(user_id,target_day,slot,conversation_id)
                VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING''',(uid,day,slot,cid))

    def enqueue(self,uid,day,kind,request_id,requester):
        require_admin()
        request_id=str(uuid.UUID(request_id))
        with self.db.transaction() as conn:
            inserted=conn.execute('''INSERT INTO private.avatar_generation_requests(request_id,user_id,target_day,kind,requested_by)
                VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING request_id''',(request_id,uid,day,kind,requester)).fetchone()
            mode=self.dialogue_mode(uid)
            if inserted and mode=='onishi':
                conn.execute("UPDATE private.avatar_generation_requests SET dialogue_mode='onishi' WHERE request_id=%s AND attempts=0 AND status='pending'",(request_id,))
            row=conn.execute('SELECT user_id,target_day::text,kind FROM private.avatar_generation_requests WHERE request_id=%s',(request_id,)).fetchone()
            if row!=(uid,day,kind):raise ValueError('要求IDが別の処理に使われています。')
            conn.execute("""UPDATE private.avatar_generation_requests SET status='pending',updated_at=now(),
                attempts=CASE WHEN result->>'skipped'='not_selected' THEN 0 ELSE attempts END
                WHERE request_id=%s AND ((status='failed' AND attempts<5) OR (status='done' AND result->>'skipped'='not_selected'))""",(request_id,))
        return self.request(request_id)

    def recent_requests(self):
        require_admin()
        with self.db.connection() as conn:
            rows=conn.execute('''SELECT request_id::text,user_id,target_day::text,kind,status,result,attempts,created_at,updated_at,COALESCE(to_jsonb(avatar_generation_requests)->>'dialogue_mode','normal')
                FROM private.avatar_generation_requests ORDER BY created_at DESC LIMIT 100''').fetchall()
        return [dict(zip(('id','user_id','day','kind','status','result','attempts','created_at','updated_at','dialogue_mode'),r)) for r in rows]

    def request(self,rid):
        require_admin()
        with self.db.connection() as conn:
            r=conn.execute('''SELECT request_id::text,user_id,target_day::text,kind,status,result,attempts,COALESCE(to_jsonb(avatar_generation_requests)->>'dialogue_mode','normal')
                FROM private.avatar_generation_requests WHERE request_id=%s''',(rid,)).fetchone()
        if not r:raise ValueError('処理が見つかりません。')
        return dict(zip(('id','user_id','day','kind','status','result','attempts','dialogue_mode'),r))

    def claim(self,rid=None):
        require_admin()
        lease=str(uuid.uuid4())
        with self.db.transaction() as conn:
            row=conn.execute('''WITH candidate AS (
                SELECT request_id FROM private.avatar_generation_requests
                WHERE (status IN ('pending','failed') OR (status='running' AND lease_until<now()))
                  AND attempts<5 AND (%s::uuid IS NULL OR request_id=%s::uuid)
                ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
                UPDATE private.avatar_generation_requests j SET status='running',lease_token=%s,
                  lease_until=now()+interval '30 minutes',attempts=attempts+1,updated_at=now()
                FROM candidate c WHERE j.request_id=c.request_id
                RETURNING j.request_id::text,j.user_id,j.target_day::text,j.kind,j.requested_by,COALESCE(to_jsonb(j)->>'dialogue_mode','normal')''',(rid,rid,lease)).fetchone()
        return dict(zip(('id','user_id','day','kind','requested_by','dialogue_mode'),row),lease=lease) if row else None

    def finish(self,job,result,success):
        require_admin()
        with self.db.transaction() as conn:
            row=conn.execute('''UPDATE private.avatar_generation_requests SET status=%s,result=%s::jsonb,
                lease_token=NULL,lease_until=NULL,updated_at=now() WHERE request_id=%s AND lease_token=%s RETURNING request_id''',
                ('done' if success else 'failed',json.dumps(result,ensure_ascii=False),job['id'],job['lease'])).fetchone()
        return bool(row)
