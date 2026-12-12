"""Synthetic integration adapter: shared workflow, in-memory originals, no external calls."""
import copy
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime,timezone
from access_control import require_owner,require_admin,admin_subject
from .news_service import NewsService
from .admin_service import AdminService
from .pwa_demo import USERS

class MemoryDB:
    def __init__(self):self.rows={t:[] for t in ('sessions','corrections','news_history','value_feedback')}
    @contextmanager
    def transaction(self):yield
    def records(self,table,uid):require_owner(uid);return copy.deepcopy([r for r in self.rows[table] if r['user_id']==uid])

class MemoryFlows:
    def __init__(self):self.rows={};self.lock=threading.RLock()
    @contextmanager
    def locked(self,uid,fid):
        require_owner(uid,write=True)
        with self.lock:yield
    def get(self,uid,fid):require_owner(uid);return copy.deepcopy(self.rows.get((uid,fid)))
    def put(self,uid,fid,data):require_owner(uid,write=True);self.rows[uid,fid]=copy.deepcopy(data)
    def recent(self,uid):require_owner(uid);return [dict(id=fid,stage=d['stage']) for (owner,fid),d in self.rows.items() if owner==uid]

class DemoNews(NewsService):
    def __init__(self):super().__init__(MemoryDB(),MemoryFlows());self.calls=0;self.saved=[]
    def make_recommendation(self,uid):
        self.calls+=1
        rows=[dict(news_id='demo-news-'+str(i),title=f'地域の新しい取り組み {i}',summary='公共交通と暮らしについて考える合成ニュースです。',ai_summary='公共交通と暮らしについて考える合成ニュースです。',category='地域',source='合成データ',url='https://example.invalid/news') for i in range(1,10)]
        return dict(recommended_news=rows[0],other_news=rows[1:],recommendation_reason='身近な暮らしの判断に関わる記事です。')
    def present(self,uid,data):
        self.db.rows['news_history'].append(dict(user_id=uid,session_id=data['session_id'],created_at=datetime.now(timezone.utc).isoformat()))
    def save_selection(self,uid,data,selected):
        self.db.rows['sessions'].append(dict(user_id=uid,session_id=data['session_id'],selected_news_id=selected['news_id'] if selected else '',none_selected=selected is None,created_at=datetime.now(timezone.utc).isoformat()))
    def selection_memory(self,uid,data):pass
    def make_prediction(self,uid,news):
        self.calls+=1
        candidates=dict(main_issue='地域の移動手段を増やすため、公共交通に投資したいですか？',gradient_opinions=[f'予算と必要性を確認して判断したいです（意見{i}）。' for i in range(1,8)],alternative_perspectives=[dict(perspective=f'視点{i}',opinion=f'利用する人の条件も確認したいです（視点{i}）。') for i in range(8,11)],is_fallback=False,generation_version='axis_v2',left_label='投資に慎重',right_label='投資を進める',axis_positions=list(range(1,8)),opinion_ids=[str(i) for i in range(1,11)],self_check=dict(natural_axis=True,ordered=True,distinct=True,question_natural=True,question_aligned=True))
        return candidates,dict(predicted_opinion_id='4',predicted_opinion_text=candidates['gradient_opinions'][3],prediction_reason='過去の合成データからの仮説です。',inferred_tendencies=['身近な人の負担や使いやすさを確かめたい'])
    def learning(self,uid,fid):
        data=self._load(uid,fid)
        if data['stage']!='saved':raise ValueError('保存済みの回答が必要です。')
        return dict(status='completed',rag_status='succeeded',individual_values=[dict(text=data['frozen']['user_added'],rating='') ] if data['frozen']['user_added'] else [],score_changes=[],score_note='ニュースの評価は個別の判断傾向として保存されます。Schwartzスコアは直接更新しません。')
    def retry_learning(self,uid,fid):return self.learning(uid,fid)
    def make_review(self,uid,data,response):
        self.calls+=1
        return dict(user_opinion=response['correction_text'] or response['selected_opinion_text'],difference_reason='判断の条件に違いがあるかもしれません。本人未確認の仮説です。')
    def persist(self,uid,data,inputs):
        cid=str(uuid.uuid5(uuid.NAMESPACE_URL,'demo-news:'+uid+data['session_id']))
        if cid not in [r['correction_id'] for r in self.saved]:
            row=dict(user_id=uid,correction_id=cid,session_id=data['session_id'],news_id=data['news']['news_id'],ai_predicted_opinion=data['prediction']['predicted_opinion_text'],user_final_opinion=inputs['final_opinion'],user_final_difference_reason=inputs['final_reason'],created_at=datetime.now(timezone.utc).isoformat(),feedback_items=inputs['feedback_items'])
            self.saved.append(row);self.db.rows['corrections'].append(row)
        return cid

class DemoReader:
    def workspaces(self,uid):
        require_admin()
        with admin_subject(uid):return self.service.store.workspace_rows(uid)

    def __init__(self,service,news):self.service=service;self.news=news
    def participants(self,search='',page=1):
        require_admin();return [dict(user_id=u,display_name=n,age=30,affiliation='デモ',position='参加者') for u,n in USERS.items() if search in u or search in n] if page==1 else []
    def catalog(self):require_admin();return {k:{} for k in ('app.participants','app.speech_style_profiles','app.news_opinion_records','app.avatar_corrections','app.avatar_workspaces','private.correction_jobs')}
    def page(self,table,**filters):
        require_admin()
        if table not in self.catalog():raise ValueError('許可されていません。')
        uid=filters.get('user_id');rows=[]
        if table=='app.participants':rows=[dict(user_id=u,display_name=n,age=30,gender='未回答',occupation='合成プロフィール',prefecture='東京都',interests='地域,科学',extraversion=50,agreeableness=50,conscientiousness=50,emotionality=50,creativity=50) for u,n in USERS.items() if not uid or u==uid]
        elif table=='app.speech_style_profiles':rows=[dict(user_id=u,preset_id='neutral') for u in USERS if not uid or u==uid]
        elif table=='app.avatar_workspaces':rows=[dict(user_id=u,root_id=w['root_id'],payload=w) for u in USERS if not uid or u==uid for w in self.workspaces(u)]
        elif table=='app.news_opinion_records':rows=[r for r in self.news.saved if not uid or r['user_id']==uid]
        return dict(rows=copy.deepcopy(rows),total=len(rows),page=1,pages=1)
    def history(self,**filters):
        require_admin();rows=[]
        for r in self.news.saved:rows.append(dict(event_key=r['correction_id'],user_id=r['user_id'],display_name=USERS[r['user_id']],kind='意見回答・訂正',topic='地域の取り組み',before_text=r['ai_predicted_opinion'],after_text=r['user_final_opinion'],reason=r['user_final_difference_reason'],event_at=r['created_at'],saved_record=r))
        for uid in USERS:
            for c in self.service.store.convs[uid]:rows.append(dict(event_key=c['id'],user_id=uid,display_name=USERS[uid],kind='My Avatar対話',topic=c['conversation_title'],event_at=str(c.get('created_at','')),saved_record=c))
            for c in self.service.store.cs[uid]:rows.append(dict(event_key=c['id'],user_id=uid,display_name=USERS[uid],kind='My Avatar訂正',topic='分身の対話',after_text=c['text'],reason=c['reason'],event_at=str(c.get('created_at','')),saved_record=c))
        for uid in USERS:
            for w in self.workspaces(uid):
                for e in w['feedback']:
                    if not e.get('confirmed_at'):continue
                    rows.append(dict(event_key=e['id'],user_id=uid,display_name=USERS[uid],kind='My Avatar肯定評価' if e['kind']=='affirmation' else 'My Avatar訂正',topic='分身の対話',after_text=e['text'],reason=e['reason'],event_at=e['confirmed_at'],saved_record=e))
                for v in w['versions'][1:]:rows.append(dict(event_key=v['id'],user_id=uid,display_name=USERS[uid],kind='My Avatar対話更新',topic='分身の対話',event_at=v['created_at'],saved_record=v))
        rows=[r for r in rows if (not filters.get('user_id') or r['user_id']==filters['user_id']) and (not filters.get('kinds') or r['kind'] in filters['kinds']) and (not filters.get('keyword') or filters['keyword'] in str(r))]
        for name in ('start','end'):
            bound=filters.get(name)
            if bound:rows=[r for r in rows if r.get('event_at') and (r['event_at'][:10]>=str(bound) if name=='start' else r['event_at'][:10]<=str(bound))]
        rows.sort(key=lambda r:r.get('event_at',''),reverse=filters.get('sort','desc')=='desc');size=filters.get('size',25);page=filters.get('page',1)
        return dict(rows=copy.deepcopy(rows[(page-1)*size:page*size]),total=len(rows),page=page,pages=max(1,(len(rows)+size-1)//size))
    def history_counts(self,uid,zone='UTC'):
        from collections import Counter
        counts=dict(Counter(r['kind'] for r in self.history(user_id=uid,size=100)['rows']))
        counts['ニュース提示']=sum(r['user_id']==uid for r in self.news.db.rows['news_history']);counts['ニュース選択']=sum(r['user_id']==uid for r in self.news.db.rows['sessions']);return counts
    def experiment_usage(self,uid):require_admin();return dict(news_usage=sum(r['user_id']==uid for r in self.news.saved),dialogue_usage=0,imported_evaluations=0,usage_complete=False)
    def dashboard(self,zone='UTC'):require_admin();return {'登録参加者数':len(USERS),'意見訂正件数':len(self.news.saved)},None
    def job_counts(self):require_admin();return {'private.correction_jobs':{}}

def attach(service):
    service.news=DemoNews();service.console=AdminService(None,DemoReader(service,service.news));return service
