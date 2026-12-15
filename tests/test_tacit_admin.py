import copy,json,unittest,uuid
from unittest.mock import Mock,patch
from fastapi.testclient import TestClient
from access_control import api_identity
from my_avatar.api import create_app,ApiSettings
from my_avatar.pwa_demo import DemoStore,DemoRepository,DemoEngine,DemoService
from my_avatar.workspace import workspace,WorkspaceConflict
from my_avatar.tacit_admin import knowledge_service
from my_avatar.tacit import tacit_repo

class AdminTacitTests(unittest.TestCase):
    def setUp(self):
        self.store=DemoStore();self.repo=DemoRepository(self.store);self.engine=DemoEngine(self.store)
        self.engine.llm=Mock(wraps=self.engine.fake_llm);self.engine.rag_save=Mock(return_value='synthetic')
        self.service=DemoService(self.repo,self.store,lambda:self.engine)
        with api_identity(admin=True):
            self.repo.set_targets(['P9001'],{'P9001':'onishi'});self.conv=self.service.generate_three('P9001','2026-12-21')[0]
        self.w=workspace(self.service);self.admin=knowledge_service(self.service)
    def stage(self,text,turn=1,kind='correction'):
        with api_identity('P9001'):
            v=self.w.view('P9001',self.conv['id'])
            e=self.w.stage('P9001',self.conv['id'],v['version_id'],v['messages'][turn]['id'],kind,text,'',str(uuid.uuid4()),compact=True)['event']
        with api_identity(admin=True):return next(s for s in self.admin.repo.sources() if s['feedback_id']==e['id'])
    def proposal(self,source):
        with api_identity(admin=True):
            self.admin.organize([source['key']],'synthetic-admin');r=self.admin.repo.read()['reviews'][-1]
            return r,r['items'][0] if r['items'] else None
    def decide(self,r,p,**changes):
        body=dict(status='confirmed',action=p['ai']['action'],target_id=p['ai']['target_id'],content=copy.deepcopy(p['draft']),conditions_reviewed=True,note='合成確認')
        body.update(changes)
        with api_identity(admin=True):return self.admin.decide(r['id'],p['id'],body,'synthetic-admin')
    def test_draft_original_and_context_survive_failed_person_learning_and_are_admin_visible(self):
        s=self.stage('私は品質を優先する。材料を先に確認する。');calls=self.engine.llm.call_count
        with api_identity(admin=True):self.assertEqual(self.admin.overview()['sources'][0]['learning_state'],'draft')
        self.assertTrue(s['original_ai_text']);self.assertTrue(s['messages']);self.assertEqual(calls,3)
        with api_identity('P9001'):
            self.w.confirm('P9001',self.conv['id'],[s['feedback_id']]);self.engine.analyze=Mock(side_effect=RuntimeError('synthetic failure'));self.w.process('P9001')
            self.assertEqual(tacit_repo(self.store).list('P9001'),[])
        with api_identity(admin=True):self.assertEqual(self.admin.repo.sources()[0]['text'],s['text'])
    def test_business_learning_never_extracts_and_does_not_change_values_or_rag(self):
        s=self.stage('この工程ではタイマーだけでなく型内圧力も確認する。')
        with api_identity('P9001'):
            before=self.store.profiles('P9001');self.w.confirm('P9001',self.conv['id'],[s['feedback_id']]);self.w.process('P9001')
            self.assertEqual(self.store.profiles('P9001'),before);self.assertEqual(self.store.learning_history('P9001'),[])
            self.assertNotIn('knowledge',self.w.view('P9001',self.conv['id']));self.engine.rag_save.assert_not_called()
        for call in self.engine.llm.call_args_list[3:]:self.assertNotIn('extracted_items',call.kwargs['json_schema']['properties'])
    def test_mixed_feedback_only_learns_the_personal_quote(self):
        s=self.stage('私は品質を優先する。材料を先に確認する。')
        with api_identity('P9001'):
            self.w.confirm('P9001',self.conv['id'],[s['feedback_id']]);self.assertEqual(self.w.process('P9001')['failed'],0)
            self.assertEqual(self.store.evidence('P9001')[0]['text'],'私は品質を優先する')
            self.assertEqual(self.engine.rag_save.call_args.args[3],'私は品質を優先する')
    def test_new_edit_append_update_and_append_only_audit(self):
        r,p=self.proposal(self.stage('この不良では最初に材料の状態を見る。'));p['draft']['content']='材料の状態を最初に確認する。'
        self.decide(r,p)
        with api_identity(admin=True):first=self.admin.entries()[0];original=copy.deepcopy(first)
        r2,p2=self.proposal(self.stage('材料ロットの記録も比較する。',turn=3));self.assertEqual(p2['ai']['action'],'append');self.decide(r2,p2)
        with api_identity(admin=True):self.assertEqual(self.admin.entries()[0]['revision'],2)
        r3,p3=self.proposal(self.stage('材料の確認手順を変更する。',turn=5));self.assertEqual(p3['ai']['action'],'update');self.decide(r3,p3)
        with api_identity(admin=True):
            data=self.admin.repo.read();self.assertEqual(len(data['entries']),1);self.assertEqual(data['entries'][0]['revision'],3)
            self.assertEqual(data['changes'][1]['before'],original);self.assertEqual(len(data['changes']),3)
            self.assertNotEqual(data['changes'][0]['ai']['after_content'],data['changes'][0]['after']['content'])
    def test_reanalysis_and_repeated_confirmation_do_not_duplicate(self):
        s=self.stage('材料を確認する。');r,p=self.proposal(s);self.decide(r,p);calls=self.engine.llm.call_count
        with api_identity(admin=True):
            self.assertTrue(self.admin.organize([s['key']],'synthetic-admin')['reused']);self.assertEqual(self.engine.llm.call_count,calls)
        self.decide(r,p)
        with api_identity(admin=True):self.assertEqual(len(self.admin.repo.read()['changes']),1)
    def test_batch_multiple_facts_empty_feedback_approval_hold_and_reject(self):
        a=self.stage('材料の状態を見る。金型の状態も記録する。');b=self.stage('この話し方にはしません。',turn=3);c=self.stage('',turn=5,kind='affirmation')
        with api_identity(admin=True):
            result=self.admin.organize([a['key'],b['key'],c['key']],'synthetic-admin');r=self.admin.repo.read()['reviews'][0]
            self.assertEqual(len(r['sources']),3);self.assertGreaterEqual(len(r['items']),2)
            self.assertFalse(any(ref['source_key']==b['key'] for p in r['items'] for g in p['ai']['extracted'] for ref in g['refs']))
        self.decide(r,r['items'][0],status='hold');self.decide(r,r['items'][0])
        self.decide(r,r['items'][1],status='rejected')
        with api_identity(admin=True):self.assertEqual(len(self.admin.entries()),1)
    def test_link_and_condition_difference_are_separate_entries(self):
        r,p=self.proposal(self.stage('材料を先に確認する。'));self.decide(r,p)
        for text,turn,action in [('関連する金型の記録も残す。',3,'link'),('別条件では材料の温度も見る。',5,'contrast')]:
            r,p=self.proposal(self.stage(text,turn));self.assertEqual(p['ai']['action'],action);self.decide(r,p)
        with api_identity(admin=True):
            entries=self.admin.entries();self.assertEqual(len(entries),3);self.assertTrue(all(e['revision']==1 for e in entries));self.assertEqual(entries[-1]['relations'][0]['kind'],'condition_difference')
    def test_stale_target_and_replaced_source_block_confirmation_without_losing_originals(self):
        r,p=self.proposal(self.stage('材料を確認する。'));self.decide(r,p)
        s=self.stage('材料ロットを見る。',turn=3);r2,p2=self.proposal(s)
        s3=self.stage('材料の記録を比較する。',turn=5);r3,p3=self.proposal(s3);self.decide(r3,p3)
        with self.assertRaises(WorkspaceConflict):self.decide(r2,p2)
        s4=self.stage('金型も確認する。',turn=3);r4,p4=self.proposal(s4);self.stage('材料の状態を別の順で確認する。',turn=3)
        with self.assertRaises(WorkspaceConflict):self.decide(r4,p4,action='new',target_id=None)
    def test_empty_source_and_unsupported_company_cannot_be_organized(self):
        with api_identity(admin=True),self.assertRaises(PermissionError):self.admin.organize(['other-company:source'],'synthetic-admin')
        r,p=self.proposal(self.stage('ありがとうございます。'));self.assertIsNone(p)
    def test_recompare_preserves_old_proposal_and_accepts_only_latest_target_revision(self):
        r,p=self.proposal(self.stage('材料を確認する。'));self.decide(r,p)
        r2,p2=self.proposal(self.stage('材料ロットも記録する。',turn=3))
        r3,p3=self.proposal(self.stage('材料の状態も残す。',turn=5));self.decide(r3,p3)
        with self.assertRaises(WorkspaceConflict):self.decide(r2,p2)
        with api_identity(admin=True):
            fresh=self.admin.recompare(r2['id'],p2['id'],'synthetic-admin')
            self.assertEqual(fresh['ai_history'][0]['before']['revision'],1);self.assertEqual(fresh['before']['revision'],2)
        self.decide(r2,fresh)
        with api_identity(admin=True):self.assertEqual(self.admin.entries()[0]['revision'],3)
    def test_unsupported_optional_fields_are_not_saved_as_facts_and_ai_original_is_kept(self):
        original=self.engine.fake_llm
        def model(prompt,**options):
            data=json.loads(original(prompt,**options))
            if 'extracted_items' in data:
                data['extracted_items'][0]['details']['equipment']='根拠にない設備X'
                data['extracted_items'][0]['claim_type']='verified'
            return json.dumps(data,ensure_ascii=False)
        self.engine.llm=Mock(side_effect=model)
        r,p=self.proposal(self.stage('材料を確認する。'))
        item=p['ai']['extracted'][0];self.assertIsNone(item['details']['equipment']);self.assertEqual(item['claim_type'],'unspecified')
        self.assertEqual(item['ai_original']['details']['equipment'],'根拠にない設備X');self.assertTrue(item['validation_notes'])
    def test_different_equipment_is_not_merged_even_when_the_model_proposes_append(self):
        r,p=self.proposal(self.stage('設備Bで材料を確認する。'));self.decide(r,p)
        with api_identity(admin=True):
            with self.admin.repo.locked() as state:state['entries'][0]['details']['equipment']='設備B'
        source=self.stage('設備Aで材料を確認する。',turn=3);original=self.engine.fake_llm
        def model(prompt,**options):
            data=json.loads(original(prompt,**options))
            if 'extracted_items' in data:data['extracted_items'][0]['details']['equipment']='設備A'
            return json.dumps(data,ensure_ascii=False)
        self.engine.llm=Mock(side_effect=model)
        with api_identity(admin=True):
            with self.assertRaises(RuntimeError):self.admin.organize([source['key']],'synthetic-admin')
            self.assertEqual(self.admin.repo.read()['reviews'][-1]['status'],'failed');self.assertEqual(len(self.admin.entries()),1)
    def test_existing_owner_confirmed_knowledge_is_readable_without_rewriting_old_table(self):
        source=self.stage('材料を先に確認する。')
        with api_identity('P9001'):
            self.w.confirm('P9001',self.conv['id'],[source['feedback_id']]);e=self.w.load('P9001',self.conv['id'])['feedback'][0]
            old=tacit_repo(self.store);row=old.propose('P9001',self.conv,e,[dict(content=source['text'],evidence_quote=source['text'],claim_type='unspecified',details={})])[0]
            old.decide('P9001',row['knowledge_id'],row['content'],'unspecified');original=copy.deepcopy(old.rows)
        with api_identity(admin=True):
            entry=self.admin.entries()[0];self.assertTrue(entry['legacy']);self.assertEqual(entry['revision'],0);self.assertEqual(old.rows,original)
    def test_every_admin_route_requires_admin_and_csrf_and_retired_owner_ui_is_closed(self):
        client=TestClient(create_app(self.service,ApiSettings(demo=True)));path='/api/admin/onishi'
        self.assertEqual(client.get(path).status_code,403)
        r=client.post('/api/login',json={'user_id':'P9001'},headers={'Origin':'http://localhost:5173'});token=r.json()['csrf']
        self.assertEqual(client.get(path).status_code,403);self.assertEqual(client.get('/api/onishi/knowledge').status_code,403)
        self.assertEqual(client.post(path+'/organize',json={'source_keys':[]},headers={'Origin':'http://localhost:5173','X-CSRF-Token':token}).status_code,403)
        for suffix in ('/reviews/'+str(uuid.uuid4())+'/proposals/'+str(uuid.uuid4()),'/reviews/'+str(uuid.uuid4())+'/proposals/'+str(uuid.uuid4())+'/recompare'):
            self.assertEqual(client.post(path+suffix,json={},headers={'Origin':'http://localhost:5173','X-CSRF-Token':token}).status_code,403)
        r=client.post('/api/admin/login',json={'code':'local-demo-admin'},headers={'Origin':'http://localhost:5173'});token=r.json()['csrf']
        self.assertEqual(client.get(path).status_code,200)
        self.assertEqual(client.post(path+'/organize',json={'source_keys':[]},headers={'Origin':'http://localhost:5173'}).status_code,403)
        self.assertEqual(client.post(path+'/organize',json={'source_keys':[],'company_id':'other'},headers={'Origin':'http://localhost:5173','X-CSRF-Token':token}).status_code,422)
