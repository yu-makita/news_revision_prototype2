"""Owner-private company knowledge. Proposals never enter personal RAG or value scores."""
import copy,json,uuid
from datetime import datetime,timezone
from access_control import require_owner

COMPANY='onishi-cork'
class TacitMigrationRequired(RuntimeError):pass
FIELDS=('user_id','company_id','knowledge_id','root_id','feedback_id','source_id','message_id','version_id','proposal_index','proposal','original_text','original_reason','context_text','content','claim_type','status','created_at','confirmed_at')

def now():return datetime.now(timezone.utc).isoformat()
def make_rows(uid,conv,event,items):
    from .onishi import is_onishi
    require_owner(uid,write=True)
    if not is_onishi(conv) or event['state']!='confirmed':raise PermissionError('本人が確定した大西コルクモードの評価だけ対象です。')
    return [dict(user_id=uid,company_id=COMPANY,knowledge_id=str(uuid.uuid5(uuid.NAMESPACE_URL,f'{COMPANY}:{uid}:{event["id"]}:{i}')),root_id=conv['id'],feedback_id=event['id'],source_id=event['source_id'],message_id=event['message_id'],version_id=event['version_id'],proposal_index=i,
                 proposal=dict(copy.deepcopy(item),original_ai_text=(event.get('comparison_context') or {}).get('original_ai_text','')),original_text=event['text'],original_reason=event.get('reason',''),context_text=conv['topic_summary'],content=item['content'],claim_type=item['claim_type'],status='proposed',created_at=now(),confirmed_at=None) for i,item in enumerate(items)]

class TacitRepo:
    def __init__(self,store):self.store=store;self.db=store.db
    def ready(self,conn):return bool(conn.execute("SELECT to_regclass('app.avatar_tacit_knowledge')").fetchone()[0])
    def propose(self,uid,conv,event,items):
        rows=make_rows(uid,conv,event,items)
        with self.db.transaction() as conn:
            if not self.ready(conn):raise TacitMigrationRequired('大西コルクモードを使うには、管理者によるSQL019の適用が必要です。')
            for row in rows:
                values=[json.dumps(row[k],ensure_ascii=False) if k=='proposal' else row[k] for k in FIELDS]
                conn.execute('INSERT INTO app.avatar_tacit_knowledge('+','.join(FIELDS)+') VALUES('+','.join(['%s']*len(FIELDS))+') ON CONFLICT DO NOTHING',values)
        return rows
    def list(self,uid,root=None,status=None,search='',limit=200,kid=None):
        require_owner(uid)
        if status not in (None,'proposed','confirmed','rejected'):raise ValueError('状態を確認してください。')
        with self.db.connection() as conn:
            if not self.ready(conn):return []
            query='SELECT '+','.join('k.'+k for k in FIELDS)+",NOT(COALESCE(w.payload->'superseded','[]'::jsonb) ? k.source_id) FROM app.avatar_tacit_knowledge k LEFT JOIN app.avatar_workspaces w ON w.user_id=k.user_id AND w.root_id=k.root_id WHERE k.user_id=%s AND k.company_id=%s"
            args=[uid,COMPANY]
            if root:query+=' AND k.root_id=%s';args.append(root)
            if kid:query+=' AND k.knowledge_id=%s';args.append(kid)
            if status:query+=' AND k.status=%s';args.append(status)
            if status=='confirmed':query+=" AND NOT(COALESCE(w.payload->'superseded','[]'::jsonb) ? k.source_id)"
            if search:query+=' AND (k.content ILIKE %s OR k.context_text ILIKE %s)';args.extend(['%'+search+'%']*2)
            rows=conn.execute(query+' ORDER BY k.created_at DESC,k.knowledge_id LIMIT %s',(*args,limit)).fetchall()
        result=[]
        for row in rows:
            d=dict(zip((*FIELDS,'active'),row))
            for key in ('knowledge_id','root_id','feedback_id','version_id','created_at','confirmed_at'):
                if d[key] is not None:d[key]=str(d[key])
            result.append(d)
        return result
    def decide(self,uid,kid,content,claim_type,reject=False):
        require_owner(uid,write=True)
        with self.db.transaction() as conn:
            row=conn.execute('SELECT status,content,claim_type FROM app.avatar_tacit_knowledge WHERE user_id=%s AND company_id=%s AND knowledge_id=%s FOR UPDATE',(uid,COMPANY,kid)).fetchone()
            if not row:raise PermissionError('このノウハウにはアクセスできません。')
            target='rejected' if reject else 'confirmed'
            if row[0]==target and (reject or (row[1],row[2])==(content,claim_type)):return
            if row[0]!='proposed':raise ValueError('確定・不採用の記録は上書きできません。')
            conn.execute('UPDATE app.avatar_tacit_knowledge SET content=%s,claim_type=%s,status=%s,confirmed_at=%s WHERE user_id=%s AND company_id=%s AND knowledge_id=%s',(row[1] if reject else content,claim_type,target,None if reject else now(),uid,COMPANY,kid))

class MemoryTacitRepo:
    def __init__(self,store):self.store=store;self.rows={}
    def propose(self,uid,conv,event,items):
        rows=make_rows(uid,conv,event,items)
        for row in rows:self.rows.setdefault((uid,row['knowledge_id']),row)
        return copy.deepcopy(rows)
    def list(self,uid,root=None,status=None,search='',limit=200,kid=None):
        require_owner(uid);invalid=self.store.invalidated(uid)
        rows=[dict(copy.deepcopy(r),active=r['source_id'] not in invalid) for (u,_),r in self.rows.items() if u==uid and (not kid or r['knowledge_id']==kid) and (not root or r['root_id']==root) and (not status or r['status']==status) and (status!='confirmed' or r['source_id'] not in invalid) and (not search or search.casefold() in (r['content']+r['context_text']).casefold())]
        return rows[::-1][:limit]
    def decide(self,uid,kid,content,claim_type,reject=False):
        require_owner(uid,write=True);r=self.rows.get((uid,kid))
        if not r:raise PermissionError('このノウハウにはアクセスできません。')
        target='rejected' if reject else 'confirmed'
        if r['status']==target and (reject or (r['content'],r['claim_type'])==(content,claim_type)):return
        if r['status']!='proposed':raise ValueError('確定・不採用の記録は上書きできません。')
        r.update(status=target,content=r['content'] if reject else content,claim_type=claim_type,confirmed_at=None if reject else now())

def tacit_repo(store):
    if not hasattr(store,'_tacit_repo'):store._tacit_repo=TacitRepo(store) if hasattr(store,'db') else MemoryTacitRepo(store)
    return store._tacit_repo
