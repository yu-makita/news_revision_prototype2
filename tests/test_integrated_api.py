"""Synthetic integrated news/admin tests; no configured database or external model."""
import copy
import unittest
import uuid
from unittest.mock import patch,Mock
from fastapi.testclient import TestClient
from my_avatar.api import create_app,ApiSettings
from my_avatar.pwa_demo import demo_service
from access_control import api_identity

class IntegratedTests(unittest.TestCase):
    def test_admin_time_interpretation_is_always_japan_even_for_old_clients(self):
        self.login(admin=True)
        with patch.object(self.service.console,'history',return_value={'rows':[],'total':0,'page':1,'pages':1}) as history:
            for query in ('','?naive_zone=UTC','?naive_zone=Asia/Tokyo'):
                self.assertEqual(self.client.get('/api/admin/console/history'+query).status_code,200)
                self.assertEqual(history.call_args.kwargs['naive_zone'],'Asia/Tokyo')
        with patch.object(self.service.console,'usage',return_value={}) as usage:
            self.assertEqual(self.client.get('/api/admin/console/users/P9001/usage?zone=UTC').status_code,200)
            usage.assert_called_once_with('P9001','Asia/Tokyo')
    def setUp(self):
        self.service=demo_service();self.client=TestClient(create_app(self.service,ApiSettings(demo=True)));self.csrf='';self.login()
    def login(self,uid='P9001',admin=False):
        r=self.client.post('/api/admin/login' if admin else '/api/login',json={'code':'local-demo-admin'} if admin else {'user_id':uid},headers={'Origin':'http://localhost:5173'})
        self.assertEqual(r.status_code,200);self.csrf=r.json()['csrf']
    def post(self,path,body=None):return self.client.post('/api'+path,json=body,headers={'Origin':'http://localhost:5173','X-CSRF-Token':self.csrf})
    def start(self):
        fid=str(uuid.uuid4());r=self.post('/news/recommend',{'request_id':fid});self.assertEqual(r.status_code,200,r.text);return fid
    def reviewed(self):
        fid=self.start();self.post(f'/news/flows/{fid}/select',{'news_id':'demo-news-1'});self.post(f'/news/flows/{fid}/predict');r=self.post(f'/news/flows/{fid}/review',{'selected_id':'none','text':'家族が使いやすい交通を優先したい。'});self.assertEqual(r.status_code,200,r.text);return fid
    def inputs(self):return dict(final_opinion='家族が使いやすい交通を優先したい。',reason='通院で必要だから。',category='状況によって判断が変わる',ratings=[dict(rating='一部合っている',correction='通院のときは時間も重視する。')],user_added='使える時間を大切にしたい。')
    def test_news_complete_confirmed_save_is_idempotent_and_counts(self):
        fid=self.reviewed();body=self.inputs();before=self.service.news.calls
        r=self.post(f'/news/flows/{fid}/save',body);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['stage'],'saved')
        self.assertEqual(self.post(f'/news/flows/{fid}/save',body).json()['correction_id'],r.json()['correction_id']);self.assertEqual(len(self.service.news.saved),1)
        self.assertEqual(self.service.news.saved[0]['user_final_opinion'],body['final_opinion']);self.assertEqual(self.service.news.saved[0]['user_final_difference_reason'],body['reason']);self.assertEqual(before,self.service.news.calls)
        self.login(admin=True);usage=self.client.get('/api/admin/console/users/P9001/usage').json();self.assertEqual(usage['news_recommendations'],1);self.assertEqual(usage['news_opinion_records'],1);self.assertEqual(usage['completed_usage']['news_usage'],1)
    def test_preview_never_saves_opinion_and_get_never_calls_model(self):
        fid=self.reviewed();self.assertEqual(self.service.news.saved,[]);before=self.service.news.calls
        for url in (f'/api/news/flows/{fid}','/api/news/history'):
            r=self.client.get(url);self.assertEqual(r.status_code,200);self.assertIn('no-store',r.headers['cache-control'])
        self.assertEqual(before,self.service.news.calls)
    def test_foreign_flow_cannot_be_read_selected_predicted_reviewed_or_saved(self):
        fid=self.reviewed();self.login('P9002')
        self.assertEqual(self.client.get(f'/api/news/flows/{fid}').status_code,404)
        for action,body in [('select',dict(news_id='demo-news-2')),('predict',None),('review',dict(selected_id='1')),('save',self.inputs())]:self.assertEqual(self.post(f'/news/flows/{fid}/{action}',body).status_code,404)
        self.assertEqual(self.client.get('/api/news/history?user_id=P9001').json()['flows'],[])
    def test_server_rejects_prediction_owner_and_hypothesis_mass_assignment(self):
        fid=self.reviewed()
        self.assertEqual(self.post(f'/news/flows/{fid}/save',dict(self.inputs(),user_id='P9002')).status_code,422)
        self.assertEqual(self.post(f'/news/flows/{fid}/save',dict(self.inputs(),prediction={'text':'injected'})).status_code,422)
        body=self.inputs();body['ratings'][0]['ai_hypothesis']='injected';self.assertEqual(self.post(f'/news/flows/{fid}/save',body).status_code,422)
    def test_none_selection_is_preserved_without_prediction_or_learning(self):
        fid=self.start();r=self.post(f'/news/flows/{fid}/select',{'news_id':'__NONE__'});self.assertEqual(r.json()['stage'],'none');self.assertEqual(self.service.news.saved,[])
        self.assertEqual(self.post(f'/news/flows/{fid}/predict').status_code,404);self.assertTrue(self.service.news.db.rows['sessions'][0]['none_selected'])
    def test_recommendation_selection_prediction_retry_are_idempotent(self):
        fid=self.start();self.post('/news/recommend',dict(request_id=fid));self.assertEqual(self.service.news.calls,1)
        for _ in range(2):self.post(f'/news/flows/{fid}/select',dict(news_id='demo-news-1'));self.post(f'/news/flows/{fid}/predict')
        self.assertEqual(len(self.service.news.db.rows['sessions']),1);self.assertEqual(self.service.news.calls,2)
        self.assertEqual(self.post(f'/news/flows/{fid}/select',dict(news_id='demo-news-2')).status_code,404)
    def test_failed_save_keeps_frozen_inputs_and_rejects_review_changes(self):
        fid=self.reviewed();body=self.inputs()
        with patch.object(self.service.news,'persist',side_effect=RuntimeError('SECRET not public')):self.assertEqual(self.post(f'/news/flows/{fid}/save',body).status_code,500)
        row=self.client.get(f'/api/news/flows/{fid}').json();self.assertEqual(row['confirmed_input']['final_opinion'],body['final_opinion']);self.assertNotIn('frozen',row)
        self.assertEqual(self.post(f'/news/flows/{fid}/review',dict(selected_id='1')).status_code,404)
        self.assertEqual(self.post(f'/news/flows/{fid}/save',dict(body,final_opinion='別の意見')).status_code,404)
        self.assertEqual(self.post(f'/news/flows/{fid}/save',body).json()['stage'],'saved')
    def test_missing_ratings_and_corrections_do_not_save(self):
        fid=self.reviewed()
        for ratings in ([],[dict(rating='違う',correction='')]):self.assertEqual(self.post(f'/news/flows/{fid}/save',dict(self.inputs(),ratings=ratings)).status_code,404)
        self.assertEqual(self.service.news.saved,[])
    def test_all_admin_routes_forbid_normal_user(self):
        urls=['users','users/P9002','users/P9002/usage','dashboard','history','catalog','records?table=app.participants','jobs']
        for path in urls:self.assertEqual(self.client.get('/api/admin/console/'+path).status_code,403,path)
        self.assertEqual(self.client.get('/api/admin/generations').status_code,403)
    def test_admin_search_profile_filters_csv_and_catalog_guard(self):
        fid=self.reviewed();self.post(f'/news/flows/{fid}/save',self.inputs());self.login(admin=True)
        self.assertEqual([u['user_id'] for u in self.client.get('/api/admin/console/users?search=P9002').json()],['P9002'])
        self.assertIn('age',self.client.get('/api/admin/console/users/P9001').json()['profile'])
        rows=self.client.get('/api/admin/console/history',params={'user_id':'P9001','kinds':'意見回答・訂正','keyword':'通院'}).json();self.assertEqual(rows['total'],1);self.assertEqual(rows['rows'][0]['reason'],'通院で必要だから。')
        self.assertEqual(self.client.get('/api/admin/console/history',params={'user_id':'P9002','kinds':'意見回答・訂正'}).json()['total'],0)
        r=self.client.get('/api/admin/console/history?csv=true');self.assertIn('text/csv',r.headers['content-type']);self.assertIn('no-store',r.headers['cache-control'])
        self.assertEqual(self.client.get('/api/admin/console/records?table=private.avatar_api_sessions').status_code,404)
        for query in ('size=500','sort=unsafe','start=2026-12-10&end=2026-12-01','naive_zone=unknown'):self.assertEqual(self.client.get('/api/admin/console/history?'+query).status_code,422)
    def test_persistence_reuses_existing_deferred_and_synchronous_paths(self):
        from news_persistence import persist_confirmed_news
        args=dict(user_id='P9001',session_id='session',news={'news_id':'n'})
        for deferred in (True,False):
            with patch('correction_jobs.deferred_enabled',return_value=deferred),patch('value_learning.schema_enabled',return_value=True),patch('correction_persistence.save_news_correction',return_value='cid') as async_save,patch('correction_persistence.save_news_records',return_value='cid') as sync_save,patch('experiment_usage.record_completed_usage') as usage:
                self.assertEqual(persist_confirmed_news(**args),'cid');(async_save if deferred else sync_save).assert_called_once_with(**args);usage.assert_called_once_with('P9001','news_answer','session','n')
    def test_shared_selection_memory_is_not_opinion_or_value(self):
        from news_selection_memory import save_selection_memory
        with patch('news_selection_memory.save_memory') as save:
            rows=[dict(news_id='n',title='記事',summary='要約')];save_selection_memory('P9001','session',rows,rows[0],'n')
            k=save.call_args.kwargs;self.assertEqual(k['memory_id'],'selection-session');self.assertIn('継続的な興味があるとは断定できない',k['text']);self.assertEqual(k['memory_type'],'selection')
    def test_selection_rag_failure_retry_does_not_duplicate_original(self):
        fid=self.start()
        with patch.object(self.service.news,'selection_memory',side_effect=RuntimeError('external failure')):
            self.assertEqual(self.post(f'/news/flows/{fid}/select',dict(news_id='demo-news-1')).json()['selection_rag'],'failed')
        self.assertEqual(self.post(f'/news/flows/{fid}/select',dict(news_id='demo-news-1')).json()['selection_rag'],'done')
        self.assertEqual(len(self.service.news.db.rows['sessions']),1)

    def test_news_learning_read_and_retry_require_saved_owner(self):
        fid=self.reviewed()
        self.assertEqual(self.client.get(f'/api/news/flows/{fid}/learning').status_code,404)
        self.post(f'/news/flows/{fid}/save',self.inputs())
        r=self.client.get(f'/api/news/flows/{fid}/learning');self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['status'],'completed');self.assertEqual(r.json()['score_changes'],[])
        self.assertEqual(self.post(f'/news/flows/{fid}/learning/retry').status_code,200)
        self.assertEqual(len(self.service.news.saved),1)
        self.login('P9002')
        self.assertEqual(self.client.get(f'/api/news/flows/{fid}/learning').status_code,404)
        self.assertEqual(self.post(f'/news/flows/{fid}/learning/retry').status_code,404)
