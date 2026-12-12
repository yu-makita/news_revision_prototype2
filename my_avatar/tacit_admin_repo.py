"""Company-scoped administrative storage; no participant RAG or value writes."""
import copy,json,uuid,threading
from contextlib import contextmanager
from access_control import require_admin
from .tacit import COMPANY,TacitMigrationRequired,now
from .domain import fingerprint

def snapshot(uid,conv,event,versions):
    version=next((v for v in versions if v['id']==event.get('version_id')),None)
    messages=(version or {}).get('messages',conv['messages'])
    original=next((m['text'] for m in messages if m.get('id')==event['message_id']),'')
    if not original and event['message_id'].rsplit(':',1)[-1].isdigit():
        turn=int(event['message_id'].rsplit(':',1)[-1]);original=next((m['text'] for m in messages if m.get('turn_index')==turn),'')
    return dict(key=f"{uid}:{conv['id']}:{event['id']}",user_id=uid,company_id=COMPANY,root_id=conv['id'],version_id=event.get('version_id',conv['id']),
        feedback_id=event['id'],message_id=event['message_id'],kind=event['kind'],text=event['text'],reason=event.get('reason',''),
        original_ai_text=(event.get('comparison_context') or {}).get('original_ai_text',original),
        context=conv['topic_summary'],story=conv.get('generation_metadata',{}).get('story',{}),
        focus_hint=conv.get('generation_metadata',{}).get('focus_hint',''),messages=copy.deepcopy(messages),
        created_at=event['created_at'],learning_state=event['state'],active=event['state']!='superseded')

class AdminTacitRepo:
    def __init__(self,service):self.service=service;self.db=service.store.db
    def ready(self,c):
        if not c.execute("SELECT to_regclass('app.avatar_tacit_reviews') IS NOT NULL").fetchone()[0]:raise TacitMigrationRequired('業務ノウハウ管理にはSQL020の適用が必要です。')
    def sources(self,lock=False):
        require_admin()
        with self.db.connection() as c:
            rows=c.execute("""SELECT w.user_id,w.root_id::text,a.payload,w.payload,a.created_at FROM app.avatar_workspaces w
              JOIN app.avatar_conversations a ON a.user_id=w.user_id AND a.conversation_id=w.root_id
              WHERE a.payload->'generation_metadata'->>'study_mode'='onishi'
               AND a.payload->'generation_metadata'->>'company_id'=%s ORDER BY w.updated_at DESC"""+(' FOR SHARE OF w' if lock else ''),(COMPANY,)).fetchall()
            legacy=c.execute("""SELECT c.user_id,c.conversation_id::text,a.payload,c.correction_id::text,c.turn_index,c.text_content,c.reason,c.created_at
              FROM app.avatar_corrections c JOIN app.avatar_conversations a USING(user_id,conversation_id)
              WHERE a.payload->'generation_metadata'->>'study_mode'='onishi' AND a.payload->'generation_metadata'->>'company_id'=%s""",(COMPANY,)).fetchall()
        result=[snapshot(uid,dict(conv,id=root),e,w['versions']) for uid,root,conv,w,_ in rows for e in w.get('feedback',[])]
        invalid={(uid,root):set(w.get('superseded',[])) for uid,root,_,w,_ in rows}
        for uid,root,conv,cid,turn,text,reason,created in legacy:
            e=dict(id=cid,message_id=f'{root}:{turn}',kind='correction',text=text,reason=reason,created_at=str(created),state='superseded' if 'avatar:'+cid in invalid.get((uid,root),set()) else 'confirmed',version_id=root)
            result.append(snapshot(uid,dict(conv,id=root),e,[]))
        return result
    def legacy(self):
        require_admin()
        with self.db.connection() as c:
            if not c.execute("SELECT to_regclass('app.avatar_tacit_knowledge') IS NOT NULL").fetchone()[0]:return []
            rows=c.execute("""SELECT k.user_id,k.knowledge_id::text,k.content,k.claim_type,k.proposal,k.status,k.created_at,k.confirmed_at,k.root_id::text,k.version_id::text,k.feedback_id::text,k.original_text,k.original_reason,k.context_text,
               NOT(COALESCE(w.payload->'superseded','[]'::jsonb) ? k.source_id)
               FROM app.avatar_tacit_knowledge k LEFT JOIN app.avatar_workspaces w ON w.user_id=k.user_id AND w.root_id=k.root_id WHERE k.company_id=%s""",(COMPANY,)).fetchall()
        return [dict(zip(('user_id','knowledge_id','content','claim_type','proposal','status','created_at','confirmed_at','root_id','version_id','feedback_id','original_text','original_reason','context','active'),r)) for r in rows]
    def state(self,c):
        self.ready(c)
        reviews=[r[0] for r in c.execute('SELECT payload FROM app.avatar_tacit_reviews WHERE company_id=%s ORDER BY created_at',(COMPANY,)).fetchall()]
        entries=[dict(r[0],revision=r[1]) for r in c.execute('SELECT payload,revision FROM app.avatar_tacit_entries WHERE company_id=%s ORDER BY created_at',(COMPANY,)).fetchall()]
        changes=[dict(change_id=str(r[0]),knowledge_id=str(r[1]),review_id=str(r[2]),proposal_id=str(r[3]),actor=r[4],before=r[5],after=r[6],ai=r[7],decision=r[8],created_at=str(r[9])) for r in c.execute('SELECT change_id,knowledge_id,review_id,proposal_id,actor,before_payload,after_payload,ai_proposal,decision,created_at FROM app.avatar_tacit_changes WHERE company_id=%s ORDER BY created_at',(COMPANY,)).fetchall()]
        return dict(reviews=reviews,entries=entries,changes=changes)
    def read(self):
        require_admin()
        with self.db.connection() as c:return self.state(c)
    @contextmanager
    def locked(self):
        require_admin()
        with self.db.transaction() as c:
            c.execute('SELECT pg_advisory_xact_lock(%s)',(int(fingerprint(['tacit-admin',COMPANY])[:15],16),))
            state=self.state(c);before=copy.deepcopy(state)
            yield state
            for r in state['reviews']:
                if r in before['reviews']:continue
                c.execute('''INSERT INTO app.avatar_tacit_reviews(company_id,review_id,fingerprint,payload) VALUES(%s,%s,%s,%s::jsonb)
                  ON CONFLICT(company_id,review_id) DO UPDATE SET payload=EXCLUDED.payload,updated_at=now()''',(COMPANY,r['id'],r['fingerprint'],json.dumps(r,ensure_ascii=False)))
            for e in state['entries']:
                if e in before['entries']:continue
                c.execute('''INSERT INTO app.avatar_tacit_entries(company_id,knowledge_id,revision,payload) VALUES(%s,%s,%s,%s::jsonb)
                  ON CONFLICT(company_id,knowledge_id) DO UPDATE SET revision=EXCLUDED.revision,payload=EXCLUDED.payload,updated_at=now()''',(COMPANY,e['id'],e['revision'],json.dumps(e,ensure_ascii=False)))
            for h in state['changes']:
                if h in before['changes']:continue
                c.execute('''INSERT INTO app.avatar_tacit_changes(company_id,change_id,knowledge_id,review_id,proposal_id,actor,before_payload,after_payload,ai_proposal,decision)
                  VALUES(%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb)''',
                  (COMPANY,h['change_id'],h['knowledge_id'],h['review_id'],h['proposal_id'],h['actor'],*[json.dumps(h[k],ensure_ascii=False) for k in ('before','after','ai','decision')]))

class MemoryAdminTacitRepo:
    def __init__(self,service):self.service=service;self.data=dict(reviews=[],entries=[],changes=[]);self.lock=threading.RLock()
    def sources(self,lock=False):
        require_admin();store=self.service.store;repo=getattr(store,'workspace_repo',None)
        if repo is None:return []
        from .onishi import is_onishi
        return [snapshot(uid,c,e,w['versions']) for (uid,root),w in repo.rows.items() for c in store.convs[uid] if c['id']==root and is_onishi(c) for e in w['feedback']]
    def legacy(self):
        require_admin();repo=getattr(self.service.store,'_tacit_repo',None)
        if repo is None:return []
        workspace=getattr(self.service.store,'workspace_repo',None)
        return [dict(copy.deepcopy(r),active=r['source_id'] not in {sid for (uid,_),w in (workspace.rows.items() if workspace else []) if uid==r['user_id'] for sid in w.get('superseded',[])}) for r in repo.rows.values() if r['company_id']==COMPANY]
    def read(self):require_admin();return copy.deepcopy(self.data)
    @contextmanager
    def locked(self):
        require_admin()
        with self.lock:
            state=copy.deepcopy(self.data)
            yield state
            self.data=state

def repository(service):
    if not hasattr(service,'_admin_tacit_repo'):service._admin_tacit_repo=MemoryAdminTacitRepo(service) if service.demo else AdminTacitRepo(service)
    return service._admin_tacit_repo
