import copy,unittest,uuid
from unittest.mock import Mock
from fastapi.testclient import TestClient
from access_control import api_identity
from my_avatar.api import create_app,ApiSettings
from my_avatar.pwa_demo import DemoStore,DemoRepository,DemoEngine,DemoService
from my_avatar.workspace import workspace
from my_avatar.tacit import tacit_repo
from my_avatar.pwa_batch import run_selected

class OnishiTests(unittest.TestCase):
    def test_numeric_settings_need_confirmed_evidence_for_initial_and_continuation_policy(self):
        from my_avatar.onishi import validate_setpoints
        for text in ('10%下げる','120度で加熱','0.2MPaで運転','30秒追加','3mmに変更'):
            with self.subTest(text=text),self.assertRaises(ValueError):validate_setpoints([{'text':text}],'')
        validate_setpoints([{'text':'0.2 MPaの記録を確認する。'}],'本人が確認した記録：0.2MPa')
        validate_setpoints([{'text':'直近1ヶ月の記録を比べたい。'}],'')
    def setUp(self):
        self.store=DemoStore();self.repo=DemoRepository(self.store);self.engine=DemoEngine(self.store)
        self.engine.llm=Mock(wraps=self.engine.fake_llm);self.engine.rag_save=Mock(return_value='synthetic-memory')
        self.service=DemoService(self.repo,self.store,lambda:self.engine)
        with api_identity(admin=True):
            self.repo.set_targets(['P9001'],{'P9001':'onishi'})
            self.convs=self.service.generate_three('P9001','2026-12-20')
        self.root=self.convs[0]['id'];self.w=workspace(self.service)
    def stage(self,text,kind='correction',turn=1):
        v=self.w.view('P9001',self.root)
        return self.w.stage('P9001',self.root,v['version_id'],v['messages'][turn]['id'],kind,text,'',str(uuid.uuid4()),compact=True)['event']
    def learn(self,text):
        with api_identity('P9001'):
            e=self.stage(text);self.w.confirm('P9001',self.root,[e['id']]);self.w.process('P9001')
            return self.w.view('P9001',self.root)
    def test_three_free_stories_share_slots_and_single_call_each(self):
        self.assertEqual(self.engine.llm.call_count,3)
        self.assertEqual(len({c['generation_metadata']['focus_hint'] for c in self.convs}),3)
        self.assertTrue(all(len(c['messages'])==6 and c['target_value_type'] is None and c['generation_metadata']['company_id']=='onishi-cork' for c in self.convs))
        with api_identity(admin=True):
            self.assertEqual([c['id'] for c in self.service.generate_three('P9001','2026-12-20')],[c['id'] for c in self.convs])
        self.assertEqual(self.engine.llm.call_count,3)
    def test_mode_snapshot_and_legacy_normal_selection(self):
        with api_identity(admin=True):
            job=self.service.enqueue('P9001','2026-12-21','extra',str(uuid.uuid4()),'manual')
            self.repo.set_targets(['P9001']) # old API still means normal
            self.assertEqual(self.repo.dialogue_mode('P9001'),'normal')
            done=self.service.run_request(job['id']);self.assertEqual(done['dialogue_mode'],'onishi');self.assertEqual(done['status'],'done')
            with api_identity('P9001'):self.assertTrue(all(self.store.conversation('P9001',cid)['generation_metadata']['study_mode']=='onishi' for cid in done['result']['conversation_ids']))
            self.repo.set_targets(['P9002'],{'P9002':'onishi'});result=run_selected(self.service,'2026-12-22',True)
            self.assertEqual(result[0]['status'],'done')
