"""Shared PWA orchestration; workers use persisted requests and existing AvatarEngine."""
from performance_metrics import timed
import uuid
from access_control import require_admin, require_owner, admin_subject, api_identity
from .domain import day_jst
from .engine import AvatarEngine
from .store import AvatarStore
from .pwa_repository import PwaRepository


def card(conv,slot=None):
    return dict(id=conv['id'],title=conv['conversation_title'],mode=conv['conversation_mode'],
        daily_date=conv.get('daily_date'),
        summary=conv['topic_summary'],opponent=conv['opponent_profile'],created_at=conv.get('created_at'),
        target_value=conv.get('target_value_type'),slot=slot,study_mode=conv.get('generation_metadata',{}).get('study_mode','normal'),
        preview=[dict(speaker=m['speaker'],text=m['text']) for m in conv['messages'][:2]])


class PwaService:
    demo=False
    def __init__(self,repo=None,store=None,engine_factory=None):
        self.repo=repo or PwaRepository()
        self.store=store or AvatarStore(self.repo.db)
        self.engine_factory=engine_factory or (lambda:AvatarEngine(self.store))

    def participant_profile(self,uid):
        require_owner(uid)
        from .public_access_api import Profile
        if self.demo:
            raw=self.public_access().profiles[uid]
        else:
            from database import get_user
            raw=get_user(uid)
        if raw is None:raise ValueError('登録情報が見つかりません。')
        values={k:raw[k] for k in Profile.model_fields if k in raw}
        for k in ('age',):
            values[k]=None if values.get(k) in (None,'') else int(values[k])
        values['big5']={k:None if v in (None,'') else int(v) for k,v in values.get('big5',{}).items()}
        if values.get('gender') not in ('未選択','男性','女性','その他'):values['gender']='未選択'
        if not values.get('prefecture'):values['prefecture']='未選択'
        values['display_name']=values.get('display_name') or uid
        return dict(user_id=uid,profile=Profile.model_validate(values).model_dump())

    def update_participant_profile(self,uid,profile):
        require_owner(uid,write=True)
        if self.demo:
            self.public_access().profiles[uid]=dict(profile)
        else:
            from database import update_user
            with self.repo.db.transaction():
                if not update_user(uid,profile):raise ValueError('登録情報が見つかりません。')
        return self.participant_profile(uid)

    def participant_login(self,uid,code,mode):
        if mode=='code':
            from participant_auth import authenticate
            return authenticate(uid,code or '')
        from database import user_exists
        return user_exists(uid)

    def admin_login(self,code):
        from participant_auth import authenticate_admin
        return authenticate_admin(code)

    def register_participant(self,profile,rid,code=None):
        from .public_access import register_user
        return register_user(profile,rid,code,self.repo.db)

    def recover_participant(self,name,age):
        from .public_access import recover
        return recover(name,age,self.repo.db)

    def today(self,uid,day=None):
        require_owner(uid)
        day=day or day_jst()
        progress=self.engagement(uid)
        return dict(day=day,conversations=[dict(card(self.store.conversation(uid,cid),slot),daily_date=day,engaged=cid in progress) for slot,cid in self.repo.slots(uid,day).items()])

    def engagement(self,uid):
        """Saved feedback counts as participation, independently of learning completion."""
        require_owner(uid)
        result={r['conversation_id'] for r in self.store.corrections(uid) if r.get('active',True)}
        for w in self.store.workspace_rows(uid):
            if any(e['state'] in ('draft','confirmed') and e['kind'] in ('correction','affirmation') for e in w.get('feedback',[])):
                result.add(w['root_id'])
        return result

    def history_score_changes(self,uid):
        """Only actual saved score changes, linked to this conversation's feedback."""
        from .learning_results import numeric
        sources={}
        for r in self.store.corrections(uid):
            if r.get('active',True):sources['avatar:'+r['id']]=r['conversation_id']
        for w in self.store.workspace_rows(uid):
            for e in w.get('feedback',[]):
                if e['state']=='confirmed':sources[e['source_id']]=w['root_id']
        result={}
        if not sources:return result
        for r in self.store.learning_history(uid):
            cid=sources.get(r['source_id'])
            if not cid or r.get('active') is False:continue
            before=numeric(r.get('before'),'score');after=numeric(r.get('after'),'score')
            if before is None or after is None or before==after:continue
            result.setdefault(cid,[]).append(dict(value=r['value'],before=before,after=after,source_id=r['source_id']))
        return result

    def calendar(self,uid,month):
        from datetime import date,timedelta
        require_owner(uid)
        start=date.fromisoformat(month+'-01')
        end=(start.replace(day=28)+timedelta(days=4)).replace(day=1)
        progress=self.engagement(uid);days={};changes=self.history_score_changes(uid)
        for day,slot,cid in self.repo.month_slots(uid,start,end):
            conv=self.store.conversation(uid,cid)
            # The third scheduled slot can internally be 'growth'. It is still
            # one of today's three; only independently requested growth is excluded.
            days.setdefault(str(day),[]).append(dict(card(conv,slot),daily_date=str(day),engaged=cid in progress,score_changes=changes.get(cid,[])))
        return dict(month=month,days=[dict(day=d,conversations=rows,completed=sum(c['engaged'] for c in rows),complete=len(rows)==3 and all(c['engaged'] for c in rows)) for d,rows in sorted(days.items())])

    def history(self,uid,limit=60):
        require_owner(uid)
        corrections=self.store.corrections(uid)
        workspaces={w['root_id']:w for w in self.store.workspace_rows(uid)}
        rows=[];progress=self.engagement(uid);changes=self.history_score_changes(uid)
        conversations=self.store.conversations(uid,limit)
        assignments=self.repo.daily_assignments(uid,[c['id'] for c in conversations])
        for conv in conversations:
            row=card(conv)
            row['daily_assigned']=conv['id'] in assignments
            if row['daily_assigned']:row['daily_date']=str(assignments[conv['id']])
            row['engaged']=conv['id'] in progress
            row['score_changes']=changes.get(conv['id'],[])
            own=[r for r in corrections if r['conversation_id']==conv['id']]
            feedback=workspaces.get(conv['id'],{}).get('feedback',[])
            row['correction_count']=len(own)+sum(e['kind']=='correction' and bool(e.get('confirmed_at')) for e in feedback)
            row['affirmation_count']=sum(e['kind']=='affirmation' and bool(e.get('confirmed_at')) for e in feedback)
            row['version_count']=len(workspaces.get(conv['id'],{}).get('versions',[])) or 1
            row['related_values']=sorted({a['value'] for r in own if r.get('analysis') for a in r['analysis'].get('assessments',[])})
            rows.append(row)
        return rows

    @timed('avatar.detail')
    def detail(self,uid,cid,version=None):
        require_owner(uid)
        conv=self.store.conversation(uid,cid)
        result=card(conv)
        result['messages']=conv['messages']
        corrections=self.store.corrections(uid,cid)
        jobs={(j['kind'],j['key']):j for j in self.store.jobs(uid)} if corrections else {}
        rows=[]
        for r in corrections:
            rows.append(dict(id=r['id'],turn_index=r['turn_index'],text=r['text'],reason=r['reason'],
                active=r.get('active',True),created_at=str(r.get('created_at','')),analysis_status=r.get('status') or jobs.get(('analysis',r['id']),{}).get('status','pending'),
                rag_status=jobs.get(('rag',r['id']),{}).get('status','pending'),
                learned=(r.get('analysis') or {}).get('summary',''),updates=[dict(value=u['value'],before=u['before'],after=u['after']) for u in self.store.updates(uid,r['id'])]))
        result['corrections']=rows
        from .workspace import workspace
        result.update(workspace(self).view(uid,cid,version))
        return result

    def correct(self,uid,cid,turn,text,reason,rid):
        require_owner(uid,write=True)
        from .onishi import is_onishi
        if is_onishi(self.store.conversation(uid,cid)):
            from .workspace import workspace
            w=workspace(self);v=w.view(uid,cid)
            message=next((m for m in v['messages'] if m['turn_index']==turn),None)
            if not message:raise ValueError('対象の発言を確認してください。')
            result=w.stage(uid,cid,v['version_id'],message['id'],'correction',text,reason,rid,compact=True)
            w.confirm(uid,cid,[result['event']['id']])
            return result['event']['id']
        return self.store.save_correction(uid,cid,turn,text,reason,rid)

    def process(self,uid):
        # Explicit user identity also applies when invoked by a background task.
        with api_identity(uid):
            from .workspace import workspace
            result=self.engine_factory().process_corrections(uid)
            result['feedback']=workspace(self).process(uid)
            return result

    def values(self,uid):
        require_owner(uid)
        return self.store.profiles(uid)

    def suggestions(self,uid,cid,turn):
        require_owner(uid)
        return self.engine_factory().suggestions(uid,cid,turn)

    @timed('avatar.growth_request')
    def growth(self,uid,value,rid,regenerate=False,before_generate=None,include_detail=False):
        require_owner(uid,write=True)
        from .workspace import workspace
        def response(conv,reused):
            result=dict(card(conv),reused=reused)
            if include_detail:result['conversation']=self.detail(uid,conv['id'])
            return result
        with self.store.exclusive(uid):
            existing=self.store.generated(uid,'user-growth:'+rid)
            if existing:
                if existing['target_value_type']!=value:raise ValueError('要求IDが別の価値観に使用されています。')
                return response(existing,True)
            latest=self.store.latest_user_growth(uid,value) if not regenerate else None
            if latest:
                data=workspace(self).repo.get(uid,latest['id'])
                if not (data or {}).get('feedback') and not self.store.corrections(uid,latest['id']):return response(latest,True)
            if before_generate:before_generate()
            return response(self.engine_factory().generate(uid,'growth',value,short_form=True,generation_key='user-growth:'+rid),False)

    def run_request(self,rid=None):
        # Only server-side worker code enters this scope; no client role flag is accepted.
        with api_identity(admin=True):
            job=self.repo.claim(rid)
            if not job:return None
            try:
                if job.get('requested_by')=='scheduled' and job['user_id'] not in self.repo.targets():
                    self.repo.finish(job,{'skipped':'not_selected','conversation_ids':[]},True)
                    return self.repo.request(job['id'])
                result=self.generate_three(job['user_id'],job['day'],job['kind'],job['id'],job.get('dialogue_mode','normal'))
                self.repo.finish(job,dict(conversation_ids=[c['id'] for c in result]),True)
            except Exception as exc:
                from failure_diagnostics import failure_code,log_failure
                result=dict(error_code=failure_code(exc))
                if getattr(exc,'slot',None) in (0,1,2):result['failed_slot']=exc.slot+1
                if getattr(exc,'mode',None) in ('daily','extra','growth','onishi'):result['mode']=exc.mode
                log_failure(result['error_code'],stage='generation',slot=result.get('failed_slot'),mode=result.get('mode'))
                self.repo.finish(job,result,False)
            return self.repo.request(job['id'])

    def generate_three(self,uid,day,kind='daily',request_id=None,dialogue_mode=None):
        require_admin()
        if kind not in ('daily','extra'):raise ValueError('不正な生成種別です。')
        dialogue_mode=dialogue_mode or self.repo.dialogue_mode(uid)
        if dialogue_mode not in ('normal','onishi'):raise ValueError('対話モードを確認してください。')
        with admin_subject(uid),self.store.exclusive(uid):
            existing=self.repo.slots(uid,day) if kind=='daily' else {}
            engine=self.engine_factory()
            result=[]
            for slot in range(3):
                if slot in existing:
                    conv=self.store.conversation(uid,existing[slot])
                else:
                    key=f'daily:{day}:{slot}' if kind=='daily' else f'manual:{request_id}:{slot}'
                    mode=('daily' if slot==0 else 'extra' if slot==1 else 'growth') if kind=='daily' else ('extra' if slot<2 else 'growth')
                    try:
                        if dialogue_mode=='onishi':
                            from .onishi import generate
                            conv=generate(engine,uid,slot,day,'daily' if kind=='daily' and slot==0 else 'extra',key)
                        else:conv=engine.generate(uid,mode,day=day,short_form=True,generation_key=key)
                        if kind=='daily':self.repo.link_slot(uid,day,slot,conv['id'])
                    except Exception as exc:
                        from failure_diagnostics import ProcessingFailure,failure_code
                        raise ProcessingFailure(failure_code(exc),slot=slot,mode='onishi' if dialogue_mode=='onishi' else mode) from None
                result.append(conv)
            return result

    def enqueue(self,uid,day,kind,rid,requester):
        require_admin()
        if uid not in {r['user_id'] for r in self.repo.roster()}:
            raise ValueError('対象ユーザーが見つかりません。')
        return self.repo.enqueue(uid,day,kind,rid,requester)
