"""Synthetic deployment-origin compatibility; no external requests or database."""
import unittest
from fastapi.testclient import TestClient
from my_avatar.api import create_app,ApiSettings,COOKIE,csrf
from my_avatar.pwa_demo import demo_service


class ShovelMeBrandingTests(unittest.TestCase):
    def setUp(self):
        self.origin='https://shovelme.onrender.com'
        self.app=create_app(demo_service(),ApiSettings(origin=self.origin,secure=True,environment='production'))
        self.client=TestClient(self.app,base_url=self.origin)

    def test_name_changes_without_renaming_api_or_cookie(self):
        self.assertEqual(self.app.title,'ShovelMe API')
        self.assertEqual(COOKIE,'avatar_session')
        self.assertEqual(self.client.get('/api/config').status_code,200)
        response=self.client.post('/api/login',json={'user_id':'P9001'},headers={'Origin':self.origin})
        self.assertEqual(response.status_code,200)
        cookie=response.headers['set-cookie']
        for text in ('avatar_session=','HttpOnly','Secure','SameSite=strict','Path=/api'):self.assertIn(text,cookie)
        self.assertNotIn('domain=',cookie.lower())
        self.assertEqual(self.client.get('/api/session').json()['user_id'],'P9001')
        self.assertEqual(response.json()['csrf'],csrf(self.client.cookies.get(COOKIE)))

    def test_old_origin_stays_rejected_after_configuration_switch(self):
        old='https://my-avatar-pwa.onrender.com'
        self.assertEqual(self.client.post('/api/login',json={'user_id':'P9001'},headers={'Origin':old}).status_code,403)
        login=self.client.post('/api/login',json={'user_id':'P9001'},headers={'Origin':self.origin})
        self.assertEqual(login.status_code,200)
        self.assertEqual(self.client.post('/api/logout',headers={'Origin':old,'X-CSRF-Token':login.json()['csrf']}).status_code,403)
        self.assertEqual(self.client.post('/api/logout',headers={'Origin':self.origin,'X-CSRF-Token':login.json()['csrf']}).status_code,200)

    def test_https_origin_does_not_add_cors_or_expose_admin(self):
        response=self.client.get('/api/config',headers={'Origin':'https://unrelated.example'})
        self.assertNotIn('access-control-allow-origin',response.headers)
        self.assertEqual(self.client.get('/api/admin/users').status_code,403)
