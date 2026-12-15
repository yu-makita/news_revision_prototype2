"""Synthetic participation/calendar/profile regressions; no database or model API."""
import copy,unittest,uuid
from unittest.mock import patch
from fastapi.testclient import TestClient
from my_avatar.api import create_app,ApiSettings
from my_avatar.pwa_demo import demo_service
from my_avatar.domain import day_jst
from access_control import api_identity

class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.service=demo_service();self.client=TestClient(create_app(self.service,ApiSettings(demo=True)))
        self.csrf=self.client.post('/api/login',json={'user_id':'P9001'},headers={'Origin':'http://localhost:5173'}).json()['csrf']
    def write(self,path,body=None,method='POST'):
        return self.client.request(method,path,json=body,headers={'Origin':'http://localhost:5173','X-CSRF-Token':self.csrf})
    def today(self):return self.client.get('/api/today').json()['conversations']
    def stage(self,c,kind='affirmation'):
        d=self.client.get('/api/conversations/'+c['id']).json()
        response=self.write('/api/conversations/'+c['id']+'/feedback',dict(version_id=d['version_id'],message_id=d['messages'][1]['id'],kind=kind,text='自分ならまず確認します。' if kind=='correction' else '',request_id=str(uuid.uuid4())))
        self.assertEqual(response.status_code,200,response.text)
        return response.json()
    def test_saved_drafts_count_once_without_learning_and_cancel(self):
        rows=self.today();self.assertFalse(any(c['engaged'] for c in rows))
        self.stage(rows[0]);self.stage(rows[0]);self.assertEqual(sum(c['engaged'] for c in self.today()),1)
        with api_identity('P9001'):self.assertEqual(len(self.service.store.evidence('P9001')),0)
        d=self.client.get('/api/conversations/'+rows[0]['id']).json();e=next(e for e in d['feedback'] if e['state']=='draft')
        self.assertEqual(self.write('/api/conversations/'+rows[0]['id']+'/feedback/'+e['id'],method='DELETE').status_code,200)
        self.assertFalse(self.today()[0]['engaged'])
    def test_three_complete_calendar_and_reload(self):
        rows=self.today()
        for i,c in enumerate(rows):
            self.stage(c,'correction' if i==0 else 'affirmation')
            interim=self.client.get('/api/history/calendar',params={'month':day_jst()[:7]}).json()['days'][0]
            self.assertEqual(interim['completed'],i+1)
            self.assertEqual(interim['complete'],i==2)
        day=day_jst();r=self.client.get('/api/history/calendar',params={'month':day[:7]});self.assertEqual(r.status_code,200,r.text)
        row=next(d for d in r.json()['days'] if d['day']==day)
        self.assertTrue(row['complete']);self.assertEqual(row['completed'],3)
        self.assertEqual({c['id'] for c in row['conversations']},{c['id'] for c in rows})
        self.assertEqual(r.json(),self.client.get('/api/history/calendar',params={'month':day[:7]}).json())
    def test_uses_assigned_day_and_excludes_growth_and_other_users(self):
        rows=self.today();self.stage(rows[0]);uid='P9001'
        self.service.repo.links[(uid,'2024-01-03')]={0:rows[0]['id']}
        with api_identity(uid):
            growth=copy.deepcopy(self.service.store.conversation(uid,rows[1]['id']));growth['conversation_mode']='growth';growth['id']=str(uuid.uuid4());self.service.store.convs[uid].append(growth)
        self.service.repo.links[('P9002','2024-01-05')]={0:rows[0]['id']}
        data=self.client.get('/api/history/calendar?month=2024-01').json()
        self.assertEqual([d['day'] for d in data['days']],['2024-01-03']);self.assertEqual(data['days'][0]['completed'],1)
    def test_profile_roundtrip_and_access(self):
        other=copy.deepcopy(self.service.public_access().profiles['P9002'])
        r=self.client.get('/api/profile');self.assertEqual(r.status_code,200,r.text);p=r.json()['profile'];p.update(display_name='更新テスト',age=42,affiliation='部署',position='担当',interests=['科学'])
        self.assertEqual(self.write('/api/profile',p,'PUT').status_code,200)
        self.assertEqual(self.client.get('/api/profile').json()['profile'],p)
        self.assertEqual(self.write('/api/profile',dict(p,user_id='P9002'),'PUT').status_code,422)
        self.assertEqual(self.client.get('/api/profile').json()['user_id'],'P9001')
        self.assertEqual(self.service.public_access().profiles['P9002'],other)
        self.assertEqual(self.client.put('/api/profile',json=p,headers={'Origin':'http://localhost:5173'}).status_code,403)
        self.write('/api/logout')
        for path in ('/api/profile','/api/history/calendar?month=2026-12'):
            self.assertEqual(self.client.get(path).status_code,401)
    def test_invalid_month_and_admin_without_participant(self):
        for m in ('2026-13','2026-1','1800-01','2101-01','anything'):
            self.assertEqual(self.client.get('/api/history/calendar',params={'month':m}).status_code,422)
        self.write('/api/logout');self.client.post('/api/admin/login',json={'code':'local-demo-admin'},headers={'Origin':'http://localhost:5173'})
        self.assertEqual(self.client.get('/api/profile').status_code,401)

    def test_history_scores_only_saved_changed_owned_feedback(self):
        from unittest.mock import patch
        c=self.today()[0];d=self.stage(c)
        with api_identity('P9001'):
            w=self.service.store.workspace_rows('P9001')[0]
            w['feedback'][0]['state']='confirmed'
            self.service.store.workspace_repo.put('P9001',w['root_id'],w)
            sid=w['feedback'][0]['source_id']
            audits=[dict(source_id=sid,value=v,before={'score':b},after={'score':a}) for v,b,a in [('快楽',12,20),('権力',0,6),('安全',50,50),('伝統',None,10)]]
            audits.append(dict(source_id='unrelated',value='達成',before={'score':1},after={'score':9}))
            with patch.object(self.service.store,'learning_history',return_value=audits):
                changes=self.service.history_score_changes('P9001')[c['id']]
            self.assertEqual([(r['value'],r['before'],r['after']) for r in changes],[('快楽',12,20),('権力',0,6)])
