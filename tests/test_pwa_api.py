"""PWA API security and orchestration with synthetic data; never opens the real DB."""
import copy
import json
import unittest
import uuid
from unittest.mock import Mock,patch
from fastapi.testclient import TestClient
from access_control import api_identity,admin_subject,require_owner,require_admin
from my_avatar.api import create_app,ApiSettings,COOKIE
from my_avatar.domain import day_jst
from my_avatar.pwa_demo import demo_service,DemoEngine,DemoStore
from my_avatar.pwa_batch import run_selected


class PwaApiTests(unittest.TestCase):
    def setUp(self):
        self.service=demo_service()
        self.client=TestClient(create_app(self.service,ApiSettings(demo=True)))
        self.csrf=''
    def login(self,uid='P9001',admin=False):
        result=self.client.post('/api/admin/login' if admin else '/api/login',
            json={'code':'local-demo-admin'} if admin else {'user_id':uid},headers={'Origin':'http://localhost:5173'})
        self.assertEqual(result.status_code,200,result.text)
        self.csrf=result.json()['csrf'];return result
    def write(self,path,body=None,method='POST'):
        return self.client.request(method,path,json=body,headers={'Origin':'http://localhost:5173','X-CSRF-Token':self.csrf})
    def test_requires_session_and_admin_is_server_verified(self):
        self.assertEqual(self.client.get('/api/today').status_code,401)
        self.assertEqual(self.client.get('/api/admin/users').status_code,403)
        self.login()
        self.assertEqual(self.client.get('/api/admin/users?admin=true').status_code,403)
        self.assertEqual(self.write('/api/admin/targets',{'user_ids':['P9002']},'PUT').status_code,403)
        self.assertEqual(self.write('/api/admin/generations',dict(user_id='P9002',request_id=str(uuid.uuid4()))).status_code,403)
    def test_origin_csrf_and_role_mass_assignment(self):
        self.assertEqual(self.client.post('/api/login',json={'user_id':'P9001'},headers={'Origin':'https://other.invalid'}).status_code,403)
        self.assertEqual(self.client.post('/api/login',json={'user_id':'P9001','admin':True},headers={'Origin':'http://localhost:5173'}).status_code,422)
        self.login()
        self.assertEqual(self.client.put('/api/admin/targets',json={'user_ids':[]},headers={'Origin':'http://localhost:5173'}).status_code,403)
        self.assertEqual(self.client.post('/api/logout',headers={'Origin':'http://localhost:5173','X-CSRF-Token':'wrong'}).status_code,403)
    def test_cookie_and_api_are_not_publicly_cached(self):
        result=self.login();header=result.headers['set-cookie'].lower()
        self.assertIn('httponly',header);self.assertIn('samesite=strict',header);self.assertIn('path=/api',header)
        self.assertNotIn(self.client.cookies.get(COOKIE),result.text)
        response=self.client.get('/api/today')
        self.assertIn('no-store',response.headers['cache-control'])
        self.assertNotIn('persona_snapshot',response.text)
        self.assertTrue(all(len(k)==64 for k in self.service.repo.sessions))
    def test_logout_revokes_session(self):
        self.login();self.assertEqual(self.write('/api/logout').status_code,200)
        self.assertEqual(self.client.get('/api/session').status_code,401)
    def test_switching_accounts_revokes_old_cookie(self):
        self.login();old=self.client.cookies.get(COOKIE)
        self.login('P9002')
        self.assertIsNone(self.service.repo.session(old))
        self.assertEqual(self.client.get('/api/session').json()['user_id'],'P9002')
    def test_other_users_dialogue_is_not_readable_or_correctable(self):
        cid=self.service.store.convs['P9001'][0]['id'];self.login('P9002')
        self.assertEqual(self.client.get('/api/conversations/'+cid).status_code,404)
        result=self.write(f'/api/conversations/{cid}/corrections',dict(turn_index=1,text='他人の訂正',request_id=str(uuid.uuid4())))
        self.assertEqual(result.status_code,404)
        self.assertEqual(self.service.store.cs['P9001'],[])
    def test_existing_id_login_read_only_pages_never_generate(self):
        self.login()
        with patch.object(self.service,'engine_factory',side_effect=AssertionError('read must not generate')):
            today=self.client.get('/api/today').json()
            self.assertEqual(len(today['conversations']),3)
            self.assertEqual(self.client.get('/api/history').status_code,200)
            self.assertEqual(self.client.get('/api/values').status_code,200)
            self.assertEqual(self.client.get('/api/conversations/'+today['conversations'][0]['id']).status_code,200)
    def test_correction_updates_values_and_preserves_dialogue(self):
        self.login();cid=self.client.get('/api/today').json()['conversations'][0]['id']
        original=self.client.get('/api/conversations/'+cid).json()['messages']
        body=dict(turn_index=1,text='家族の体調を見て、無理のない予定を選びたいです。',reason='翌日に負担を残したくないからです。',request_id=str(uuid.uuid4()))
        self.assertEqual(self.write(f'/api/conversations/{cid}/corrections',body).status_code,201)
        self.assertEqual(self.write(f'/api/conversations/{cid}/corrections',body).status_code,201)
        detail=self.client.get('/api/conversations/'+cid).json()
        self.assertEqual(detail['messages'],original);self.assertEqual(len(detail['corrections']),1)
        self.assertEqual(detail['corrections'][0]['rag_status'],'done')
        self.assertEqual(detail['corrections'][0]['analysis_status'],'done')
        safety=next(p for p in self.client.get('/api/values').json() if p['value']=='安全')
        self.assertGreater(safety['score'],50);self.assertGreater(safety['learning'],0)
    def test_opponent_cannot_be_corrected(self):
        self.login();cid=self.client.get('/api/today').json()['conversations'][0]['id']
        self.assertEqual(self.write(f'/api/conversations/{cid}/corrections',dict(turn_index=0,text='訂正',request_id=str(uuid.uuid4()))).status_code,404)
        self.assertEqual(self.service.store.cs['P9001'],[])
    def test_analysis_failure_keeps_original_and_retry_works(self):
        self.login();cid=self.client.get('/api/today').json()['conversations'][0]['id']
        with patch.object(self.service,'engine_factory',side_effect=RuntimeError('SENSITIVE SECRET')):
            r=self.write(f'/api/conversations/{cid}/corrections',dict(turn_index=1,text='本人が確定した言葉',request_id=str(uuid.uuid4())))
        self.assertEqual(r.status_code,201);self.assertNotIn('SENSITIVE',r.text)
        self.assertEqual(len(self.service.store.cs['P9001']),1)
        self.assertEqual(self.write('/api/corrections/retry').status_code,202)
        self.assertEqual(self.client.get('/api/conversations/'+cid).json()['corrections'][0]['analysis_status'],'done')
    def test_suggestions_do_not_learn_until_saved(self):
        self.login();cid=self.client.get('/api/today').json()['conversations'][0]['id']
        r=self.write(f'/api/conversations/{cid}/suggestions',{'turn_index':1})
        self.assertEqual(r.status_code,200);self.assertEqual(len(r.json()['suggestions']),2)
        self.assertEqual(self.service.store.cs['P9001'],[]);self.assertEqual(self.service.store.es['P9001'],[])
    def test_admin_targets_and_manual_three_are_durable_and_idempotent(self):
        self.login(admin=True)
        self.assertEqual(self.write('/api/admin/targets',{'user_ids':['P9002']},'PUT').status_code,200)
        self.assertEqual([u['user_id'] for u in self.client.get('/api/admin/users').json()['users'] if u['enabled']],['P9002'])
        rid=str(uuid.uuid4());body=dict(user_id='P9002',kind='daily',request_id=rid)
        self.assertEqual(self.write('/api/admin/generations',body).status_code,202)
        self.assertEqual(self.client.get('/api/admin/generations/'+rid).json()['status'],'done')
        self.assertEqual(self.write('/api/admin/generations',body).status_code,202)
        self.assertEqual(len(self.service.store.convs['P9002']),3)
        for c in self.service.store.convs['P9002']:
            self.assertTrue(all(1<=len(m['text'])<=120 for m in c['messages']))
    def test_own_growth_dialogue_has_short_messages(self):
        self.login();r=self.write('/api/growth',dict(value='伝統',request_id=str(uuid.uuid4())))
        self.assertEqual(r.status_code,200);cid=r.json()['id']
        d=self.client.get('/api/conversations/'+cid).json()
        self.assertEqual(d['target_value'],'伝統');self.assertEqual(d['mode'],'growth')
        self.assertTrue(all(1<=len(m['text'])<=120 for m in d['messages']))
    def test_login_throttling_is_enforced(self):
        with patch.object(self.service.repo,'allow_login',return_value=False):
            self.assertEqual(self.client.post('/api/login',json={'user_id':'P9001'},headers={'Origin':'http://localhost:5173'}).status_code,429)
    def test_demo_cannot_be_enabled_for_public_production(self):
        with self.assertRaises(ValueError):create_app(settings=ApiSettings(origin='https://avatar.example',secure=True,environment='production',demo=True))
        with self.assertRaises(ValueError):create_app(settings=ApiSettings(origin='http://avatar.example',secure=False,environment='production'))
    def test_production_cookie_is_secure(self):
        client=TestClient(create_app(self.service,ApiSettings(origin='https://avatar.example',secure=True,environment='production')),base_url='https://avatar.example')
        r=client.post('/api/login',json={'user_id':'P9001'},headers={'Origin':'https://avatar.example'})
        self.assertIn('secure',r.headers['set-cookie'].lower())


class DailyPlanTests(unittest.TestCase):
    def test_disabled_scheduled_request_is_skipped_before_generation(self):
        service=demo_service();rid=str(uuid.uuid4())
        with api_identity(admin=True):
            service.repo.set_targets(['P9002'])
            service.enqueue('P9002',day_jst(),'daily',rid,'scheduled')
            service.repo.set_targets([])
            self.assertEqual(service.run_request(rid)['result']['skipped'],'not_selected')
            self.assertEqual(service.store.convs['P9002'],[])
            service.repo.set_targets(['P9002'])
            service.enqueue('P9002',day_jst(),'daily',rid,'scheduled')
            self.assertEqual(service.run_request(rid)['status'],'done')
            self.assertEqual(len(service.store.convs['P9002']),3)
    def test_scheduler_generates_only_selected_users(self):
        service=demo_service()
        with api_identity(admin=True):
            service.repo.set_targets(['P9002'])
            service.store.convs['P9002']=[]
            result=run_selected(service,day_jst(),True)
            self.assertEqual([r['status'] for r in result],['done'])
            self.assertEqual(len(service.store.convs['P9002']),3)
            count=len(service.store.convs['P9001'])
            run_selected(service,day_jst(),True)
            self.assertEqual(len(service.store.convs['P9002']),3);self.assertEqual(len(service.store.convs['P9001']),count)
    def test_empty_selection_does_not_generate_and_dry_run_does_not_write(self):
        service=demo_service()
        with api_identity(admin=True),patch.object(service,'generate_three',side_effect=AssertionError('must not generate')):
            service.repo.set_targets([]);self.assertEqual(run_selected(service,day_jst(),True),[])
            service.repo.set_targets(['P9002']);self.assertEqual(run_selected(service,day_jst(),False)[0]['missing'],3)
    def test_partial_failure_reuses_saved_generation_keys(self):
        service=demo_service();rid=str(uuid.uuid4())
        engine=DemoEngine(service.store);calls=0
        def generate(*args,**kwargs):
            nonlocal calls
            calls+=1
            if calls==2:raise RuntimeError('temporary')
            return engine.generate(*args,**kwargs)
        with api_identity(admin=True):
            service.enqueue('P9002',day_jst(),'extra',rid,'test')
            with patch.object(service,'engine_factory',return_value=Mock(generate=generate)):
                self.assertEqual(service.run_request(rid)['status'],'failed')
            self.assertEqual(len(service.store.convs['P9002']),1)
            service.enqueue('P9002',day_jst(),'extra',rid,'test')
            self.assertEqual(service.run_request(rid)['status'],'done')
            self.assertEqual(len(service.store.convs['P9002']),3)
    def test_api_identity_is_enforced_in_legacy_storage_boundaries(self):
        with api_identity('P9001'):
            require_owner('P9001')
            with self.assertRaises(PermissionError):require_owner('P9002')
            with self.assertRaises(PermissionError):require_admin()
        with api_identity(admin=True):
            with self.assertRaises(PermissionError):require_owner('P9002')
            with admin_subject('P9002'):require_owner('P9002')
    def test_blank_output_is_validated_and_bounded_retries_preserve_storage(self):
        store=DemoStore();engine=DemoEngine(store)
        output=Mock(return_value=json.dumps(dict(conversation_title='話題',conversation_mode='extra',topic_summary='概要',topic_source_ids=[],
            opponent_profile=dict(name='相手',role='架空AI',stance='別視点'),target_value_type=None,
            messages=[dict(turn_index=i,speaker='opponent' if i%2==0 else 'avatar',text='   ',referenced_memory_ids=[]) for i in range(6)],generation_metadata={'persona_version':'test'})))
        engine.llm=output
        with api_identity('P9001'),patch('my_avatar.engine.time.sleep'),self.assertRaises(RuntimeError):
            engine.generate('P9001','extra',short_form=True,generation_key='short-test')
        self.assertEqual(output.call_count,3);self.assertEqual(store.convs['P9001'],[])


if __name__=='__main__':unittest.main()
