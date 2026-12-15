import unittest
import uuid
from unittest.mock import patch
from fastapi.testclient import TestClient
from my_avatar.api import create_app,ApiSettings
from my_avatar.pwa_demo import demo_service

class WorkspaceApiTests(unittest.TestCase):
    def setUp(self):
        self.service=demo_service();self.client=TestClient(create_app(self.service,ApiSettings(demo=True)));self.login()
        self.root=self.client.get('/api/today').json()['conversations'][0]['id']
    def login(self,uid='P9001'):
        r=self.client.post('/api/login',json=dict(user_id=uid),headers={'Origin':'http://localhost:5173'});self.csrf=r.json()['csrf']
    def post(self,path,body):return self.client.post('/api'+path,json=body,headers={'Origin':'http://localhost:5173','X-CSRF-Token':self.csrf})
    def detail(self):return self.client.get('/api/conversations/'+self.root).json()
    def stage(self,kind='affirmation',turn=1):
        d=self.detail();return self.post('/conversations/'+self.root+'/feedback',dict(version_id=d['version_id'],message_id=d['messages'][turn]['id'],kind=kind,text='予定より先に役割の負担を確認したい。',reason='無理を避けたい。',request_id=str(uuid.uuid4())))
    def test_extend_then_correct_initial_turn_keeps_one_revision_and_all_history(self):
        initial=self.detail();extended=self.post('/conversations/'+self.root+'/versions',dict(version_id=initial['version_id'],kind='extend',request_id=str(uuid.uuid4()),compact=True)).json()
        self.assertEqual(len(extended['messages']),12)
        late=self.stage(turn=9).json()['feedback'][-1]
        self.assertEqual(self.post('/conversations/'+self.root+'/learning/confirm',dict(event_ids=[late['id']])).status_code,200)
        history=self.client.get('/api/values/history').json();self.assertTrue(history)
        correction=self.stage(kind='correction',turn=1).json()['feedback'][-1];current=self.detail()
        response=self.post('/conversations/'+self.root+'/versions',dict(version_id=current['version_id'],kind='revise',message_id=current['messages'][1]['id'],correction_id=correction['id'],request_id=str(uuid.uuid4()),compact=True))
        self.assertEqual(response.status_code,200,response.text);revised=response.json()
        self.assertEqual(len(revised['messages']),12);self.assertEqual(revised['messages'][:2],extended['messages'][:2]);self.assertEqual([v['kind'] for v in revised['versions']],['original','extend','revise'])
        self.assertTrue(any(e['id']==late['id'] for e in revised['feedback_history']));self.assertFalse(any(e['id']==late['id'] for e in revised['feedback']))
        self.assertEqual(self.client.get('/api/values/history').json(),history)
        self.assertEqual(self.client.get('/api/conversations/'+self.root+'?version_id='+initial['version_id']).json()['messages'],initial['messages'])
        self.assertEqual(self.client.get('/api/conversations/'+self.root+'?version_id='+extended['version_id']).json()['messages'],extended['messages'])
        self.assertEqual(self.detail()['messages'],revised['messages'])
    def test_explicit_confirm_status_history_and_idempotence(self):
        r=self.stage();self.assertEqual(r.status_code,200,r.text);event=r.json()['feedback'][0]
        self.assertEqual(event['state'],'draft');self.assertEqual(self.client.get('/api/values/history').json(),[])
        path='/conversations/'+self.root+'/learning/confirm';body=dict(event_ids=[event['id']])
        self.assertEqual(self.post(path,body).status_code,200);d=self.detail();self.assertEqual(d['feedback'][0]['analysis_status'],'done')
        history=self.client.get('/api/values/history').json();self.assertEqual(len(history),10)
        self.assertEqual(self.post(path,body).status_code,200);self.assertEqual(self.client.get('/api/values/history').json(),history)
        result=d['learning_result'];self.assertEqual(result['counts']['affirmations'],1)
        self.assertEqual(result['analysis_state'],'completed');self.assertEqual(result['compared_events'],1)
        self.assertEqual(self.detail()['learning_result'],result)
        self.assertEqual(d['feedback_history'][0]['updates'],history)
        self.assertTrue(all(r['evidence']['confirmation_id']==d['latest_batch'] and r['evidence']['confirmed_at'] for r in history))
        by_value={row['value']:row for row in history}
        for row in result['values']:
            self.assertEqual(row['before'],by_value[row['value']]['before'])
            self.assertEqual(row['after'],by_value[row['value']]['after'])
    def test_extension_restores_version_and_original_is_still_readable(self):
        d=self.detail();body=dict(version_id=d['version_id'],request_id=str(uuid.uuid4()),kind='extend')
        r=self.post('/conversations/'+self.root+'/versions',body);self.assertEqual(r.status_code,200,r.text);self.assertEqual(len(r.json()['messages']),12)
        self.assertEqual(self.post('/conversations/'+self.root+'/versions',body).json()['version_id'],r.json()['version_id'])
        old=self.client.get('/api/conversations/'+self.root+'?version_id='+d['version_id']).json()
        self.assertEqual(old['messages'],d['messages']);self.assertEqual(len(self.detail()['messages']),12)
    def test_analysis_failure_restores_failure_without_fabricated_value_changes(self):
        event=self.stage('correction').json()['feedback'][0]
        with patch('my_avatar.pwa_demo.DemoEngine.analyze',side_effect=RuntimeError('synthetic failure')):
            self.post('/conversations/'+self.root+'/learning/confirm',dict(event_ids=[event['id']]))
        result=self.detail()['learning_result']
        self.assertEqual(result['analysis_state'],'failed');self.assertEqual(result['update_state'],'not_recorded')
        self.assertEqual(result['rag_state'],'blocked');self.assertEqual(result['values'],[])
        self.assertEqual(self.detail()['learning_result'],result)
    def test_compact_stage_and_one_revision_per_correction(self):
        from my_avatar.pwa_demo import DemoEngine
        from unittest.mock import Mock
        d=self.detail();mid=d['messages'][1]['id'];path='/conversations/'+self.root
        body=dict(version_id=d['version_id'],message_id=mid,kind='correction',text='先に条件を確認してから決めたい。',request_id=str(uuid.uuid4()),compact=True)
        with patch.object(self.service.store,'learning_history',side_effect=AssertionError('draft must not load learning history')):
            r=self.post(path+'/feedback',body)
        self.assertEqual(r.status_code,200,r.text);p=r.json();self.assertTrue(p['feedback_patch']);self.assertNotIn('messages',p);self.assertNotIn('comparison_context',p['event'])
        engine=DemoEngine(self.service.store);engine.llm=Mock(wraps=engine.fake_llm)
        request=dict(version_id=d['version_id'],message_id=mid,kind='revise',correction_id=p['event']['id'],request_id=str(uuid.uuid4()),compact=True)
        with patch.object(self.service,'engine_factory',return_value=engine),patch.object(self.service.store,'learning_history',side_effect=AssertionError('generation response must not load learning history')):
            response=self.post(path+'/versions',request)
            self.assertEqual(response.status_code,200,response.text)
            new=response.json();self.assertTrue(new['compact_view']);self.assertNotIn('learning_result',new)
            again=dict(request,version_id=new['version_id'],request_id=str(uuid.uuid4()))
            self.assertEqual(self.post(path+'/versions',again).status_code,409)
            self.assertEqual(engine.llm.call_count,1)
        self.assertEqual(self.detail()['revision_uses'][p['event']['id']]['status'],'done')
    def test_foreign_owner_no_mass_assignment_and_missing_csrf(self):
        r=self.stage();event=r.json()['feedback'][0];d=self.detail();self.login('P9002')
        self.assertEqual(self.client.get('/api/conversations/'+self.root).status_code,404)
        self.assertEqual(self.post('/conversations/'+self.root+'/learning/confirm',dict(event_ids=[event['id']])).status_code,404)
        self.assertEqual(self.client.get('/api/values/history').json(),[])
        self.login();body=dict(version_id=d['version_id'],message_id=d['messages'][1]['id'],kind='affirmation',request_id=str(uuid.uuid4()),user_id='P9002')
        self.assertEqual(self.post('/conversations/'+self.root+'/feedback',body).status_code,422)
        body.pop('user_id');self.assertEqual(self.client.post('/api/conversations/'+self.root+'/feedback',json=body,headers={'Origin':'http://localhost:5173'}).status_code,403)
    def test_generated_opponent_cannot_be_approved_and_stale_version_conflicts(self):
        d=self.detail();body=dict(version_id=d['version_id'],message_id=d['messages'][0]['id'],kind='affirmation',request_id=str(uuid.uuid4()))
        self.assertEqual(self.post('/conversations/'+self.root+'/feedback',body).status_code,404)
        self.post('/conversations/'+self.root+'/versions',dict(version_id=d['version_id'],request_id=str(uuid.uuid4()),kind='extend'))
        body['message_id']=d['messages'][1]['id'];self.assertEqual(self.post('/conversations/'+self.root+'/feedback',body).status_code,409)
    def test_suggestions_never_confirm_and_cancel_never_creates_evidence(self):
        d=self.detail();path='/conversations/'+self.root
        r=self.post(path+'/feedback/suggestions',dict(version_id=d['version_id'],message_id=d['messages'][1]['id']))
        self.assertEqual(r.status_code,200,r.text);self.assertEqual(self.detail()['feedback'],[])
        event=self.stage().json()['feedback'][0]
        r=self.client.delete('/api'+path+'/feedback/'+event['id'],headers={'Origin':'http://localhost:5173','X-CSRF-Token':self.csrf})
        self.assertEqual(r.status_code,200);self.assertEqual(self.detail()['feedback'],[]);self.assertEqual(self.client.get('/api/values/history').json(),[])
