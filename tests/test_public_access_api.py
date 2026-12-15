import copy,unittest,uuid
from unittest.mock import patch
from fastapi.testclient import TestClient
from access_control import api_identity,require_owner
from my_avatar.api import create_app,ApiSettings
from my_avatar.public_access_api import Profile
from my_avatar.public_access import OPTIONS
from my_avatar.pwa_demo import demo_service

class PublicAccessTests(unittest.TestCase):
    def setUp(self):
        self.service=demo_service();self.client=TestClient(create_app(self.service,ApiSettings(demo=True)))
        self.body=dict(profile=Profile(display_name='登録テスト').model_dump(),request_id=str(uuid.uuid4()))
    def post(self,path,body=None):return self.client.post('/api'+path,json=body,headers={'Origin':'http://localhost:5173'})
    def test_form_options_match_existing_user_form(self):
        r=self.client.get('/api/registration-options');self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['prefectures'],OPTIONS['prefectures']);self.assertEqual(len(r.json()['speech_styles']),6)
        import ast
        from pathlib import Path
        tree=ast.parse(Path('user_form.py').read_text(encoding='utf-8'))
        form=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='show_user_registration_form')
        for node in ast.walk(form):
            if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='prefectures' for t in node.targets):self.assertEqual(ast.literal_eval(node.value),OPTIONS['prefectures'])
        self.assertEqual(self.body['profile']['big5'],dict.fromkeys(['extraversion','agreeableness','conscientiousness','emotionality','creativity'],50))
    def test_registration_issues_id_once_without_login_or_generation(self):
        with patch('my_avatar.pwa_demo.DemoEngine.generate',side_effect=AssertionError('registration must not generate')):
            r=self.post('/register',self.body);self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(self.post('/register',self.body).json(),r.json())
        self.assertEqual(len(self.service.store.convs),3);self.assertNotIn('set-cookie',r.headers)
        self.assertEqual(self.client.get('/api/session').status_code,401)
        self.assertEqual(self.client.get('/api/values').status_code,401)
        self.assertEqual(self.post('/login',{'user_id':r.json()['user_id']}).status_code,200)
    def test_changed_retry_cannot_overwrite_registration(self):
        self.post('/register',self.body);changed=copy.deepcopy(self.body);changed['profile']['display_name']='別の氏名'
        self.assertEqual(self.post('/register',changed).status_code,409)
        self.assertEqual(len(self.service.store.convs),3)
    def test_optional_blanks_and_full_profile_are_preserved(self):
        p=self.body['profile'];p.update(age=0,affiliation='研究室',position='学生',occupation=None,prefecture='海外',interests=['科学','IT・テクノロジー'],speech_style_id='frank');p['big5']['extraversion']=None
        r=self.post('/register',self.body);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.service.public_access().profiles[r.json()['user_id']],p)
    def test_validation_rejects_roles_names_ranges_and_unknown_choices(self):
        for change in [dict(display_name='  '),dict(age=131),dict(age=True),dict(prefecture='架空県'),dict(interests=['架空分野']),dict(speech_style_id='admin'),dict(admin=True),dict(big5={'extraversion':101}),dict(big5={'extraversion':50.5})]:
            body=copy.deepcopy(self.body);body['profile'].update(change)
            with self.subTest(change=change):self.assertEqual(self.post('/register',body).status_code,422)
        self.assertEqual(len(self.service.store.convs),2)
    def test_public_mutations_still_require_same_origin(self):
        for path,body in [('/register',self.body),('/recover-id',dict(display_name='デモ参加者1',age=31))]:
            self.assertEqual(self.client.post('/api'+path,json=body).status_code,403)
            self.assertEqual(self.client.post('/api'+path,json=body,headers={'Origin':'https://other.invalid'}).status_code,403)
    def test_recovery_exact_unique_name_and_age_returns_only_id_and_never_logs_in(self):
        r=self.post('/recover-id',dict(display_name=' デモ参加者1 ',age=31))
        self.assertEqual(r.json(),dict(status='matched',user_id='P9001'));self.assertNotIn('set-cookie',r.headers)
        self.assertEqual(self.client.get('/api/session').status_code,401)
        self.assertEqual(self.client.get('/api/values').status_code,401)
    def test_wrong_or_ambiguous_recovery_never_discloses_ids(self):
        wrong=self.post('/recover-id',dict(display_name='デモ参加者1',age=32)).json()
        self.service.public_access().profiles['P9002']=dict(display_name='デモ参加者1',age=31)
        ambiguous=self.post('/recover-id',dict(display_name='デモ参加者1',age=31)).json()
        self.assertEqual(wrong,ambiguous);self.assertNotIn('P900',str(wrong))
    def test_authenticated_and_admin_sessions_cannot_use_public_account_operations(self):
        for path,body in [('/login',dict(user_id='P9001')),('/admin/login',dict(code='local-demo-admin'))]:
            self.post(path,body)
            self.assertEqual(self.post('/register',self.body).status_code,403)
            self.assertEqual(self.post('/recover-id',dict(display_name='デモ参加者1',age=31)).status_code,403)
    def test_code_login_mode_preserves_credential_requirement(self):
        self.client=TestClient(create_app(self.service,ApiSettings(demo=True,login_mode='code')))
        self.assertEqual(self.post('/register',self.body).status_code,422)
        self.body['access_code']='synthetic-new-login-code';r=self.post('/register',self.body);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.post('/login',dict(user_id=r.json()['user_id'],code='wrong')).status_code,401)
        self.assertEqual(self.post('/login',dict(user_id=r.json()['user_id'],code=self.body['access_code'])).status_code,200)
    def test_anonymous_registration_does_not_allow_generic_owner_access(self):
        with api_identity():
            with self.assertRaises(PermissionError):require_owner('P9001',write=True)
