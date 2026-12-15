import unittest
import uuid
from unittest.mock import patch
from tests.test_workspace_api import WorkspaceApiTests


class GrowthResumeTests(WorkspaceApiTests):
    def test_generation_can_return_full_detail_without_unrelated_history(self):
        with patch.object(self.service.store,'learning_history',side_effect=AssertionError('new dialogue must not load learning history')):
            r=self.post('/growth',dict(value='権力',include_detail=True,request_id=str(uuid.uuid4())))
            self.assertEqual(r.status_code,200,r.text)
            root=r.json();self.assertEqual(root['conversation']['id'],root['id'])
            self.assertEqual(len(root['conversation']['messages']),6)
            self.assertEqual(root['conversation']['feedback'],[])
            self.assertIsNone(root['conversation']['learning_result'])
            self.assertEqual(root['conversation'],self.client.get('/api/conversations/'+root['id']).json())

    def growth(self,value='権力',regenerate=False,rid=None):
        r=self.post('/growth',dict(value=value,regenerate=regenerate,request_id=rid or str(uuid.uuid4())))
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def test_unreviewed_reused_and_force_preserves_original(self):
        first=self.growth();self.assertFalse(first['reused'])
        original=self.client.get('/api/conversations/'+first['id']).json()
        with patch('my_avatar.pwa_demo.DemoEngine.generate',side_effect=AssertionError('must reuse')):
            self.assertEqual(self.growth()['id'],first['id'])
        rid=str(uuid.uuid4());second=self.growth(regenerate=True,rid=rid)
        self.assertNotEqual(first['id'],second['id'])
        self.assertEqual(self.growth(regenerate=True,rid=rid)['id'],second['id'])
        self.assertEqual(self.growth()['id'],second['id'])
        self.assertEqual(self.client.get('/api/conversations/'+first['id']).json(),original)

    def test_each_feedback_kind_means_reviewed_and_values_separate(self):
        for kind in ('affirmation','correction'):
            self.root=self.growth(regenerate=True)['id']
            self.assertEqual(self.stage(kind).status_code,200)
            self.assertNotEqual(self.growth()['id'],self.root)
        self.assertNotEqual(self.growth('安全')['id'],self.growth()['id'])
        self.assertEqual(self.client.get('/api/values/history').json(),[])

    def test_owner_isolation_and_resume_does_not_consume_generation_quota(self):
        first=self.growth()
        with patch.object(self.service.repo,'allow_login',return_value=False):
            self.assertEqual(self.growth()['id'],first['id'])
            denied=self.post('/growth',dict(value='権力',regenerate=True,request_id=str(uuid.uuid4())))
            self.assertEqual(denied.status_code,429)
        self.login('P9002')
        self.assertNotEqual(self.growth()['id'],first['id'])
        self.assertNotEqual(self.client.get('/api/conversations/'+first['id']).status_code,200)
