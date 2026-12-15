"""Synthetic versioning, accumulation, explicit confirmation and failure recovery."""
import copy
import json
import unittest
import uuid
from unittest.mock import patch,Mock
from access_control import api_identity
from my_avatar.domain import calculate
from my_avatar.pwa_demo import demo_service,DemoEngine
from my_avatar.workspace import workspace,Workspace,WorkspaceConflict

def identifier():return str(uuid.uuid4())
def source(i,importance=80,uncertainty=0):
    return dict(source_id=str(i),origin_id=str(i),text=(f'第{i}案件では自分で方針を選び、費用の責任も負いたい。' if i==0 else ['家族の予定が重なった休日には、まず子どもの送り迎えを引き受けたい。','仕事の提出期限が迫っているなら、上司が指定した形式で資料を出す方を選ぶ。','初めての海外旅行では、移動の安全性と同行者の希望を優先したい。','趣味のイベントで参加者が困っていたら、規則を確認して手伝いたい。'][i%4]),reason='選んだ責任を引き受けたい',confirmed=True,context=f'状況{i}',assessments=[dict(value='自主性',relevance=80,importance=importance,uncertainty=uncertainty,situation=f'状況{i}',reason='選んだ責任を引き受けたい',priority='',exception='',interpretation='自分で選ぶ',unknown='')])

class CoverageTests(unittest.TestCase):
    def test_addition_is_monotone_even_when_scores_and_confidence_fall(self):
        rows=[source(0)];previous=calculate(rows,'自主性');initial=previous['score']
        for i in range(1,25):
            rows.append(source(i,-90,95));current=calculate(rows,'自主性')
            self.assertGreaterEqual(current['learning'],previous['learning']);previous=current
        self.assertLess(previous['score'],initial);self.assertEqual(previous['uncertainty'],95)
    def test_duplicates_and_order_do_not_inflate_coverage(self):
        rows=[source(2),source(3)];old=calculate(rows,'自主性')
        duplicate=copy.deepcopy(rows[0]);duplicate['source_id']='lexically-earlier';duplicate['origin_id']='other'
        self.assertEqual(calculate([duplicate,*reversed(rows)],'自主性')['learning'],old['learning'])
    def test_invalidation_can_reduce_coverage_and_empty_is_zero(self):
        rows=[source(1),source(2)];old=calculate(rows,'自主性')['learning'];rows[1]['active']=False
        self.assertLess(calculate(rows,'自主性')['learning'],old)
        self.assertEqual(calculate([],'自主性')['learning'],0)
    def test_unconfirmed_and_ai_only_detail_do_not_count(self):
        row=source(0);row['confirmed']=False
        self.assertEqual(calculate([row],'自主性')['learning'],0)
        row['confirmed']=True;row['reason']='';row['assessments'][0].update(reason='本人の言っていない理由',priority='捏造',exception='捏造')
        self.assertEqual(calculate([row],'自主性')['c'],0)

class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.service=demo_service();self.uid='P9001';self.scope=api_identity(self.uid);self.scope.__enter__();self.addCleanup(self.scope.__exit__,None,None,None)
        self.w=workspace(self.service);self.root=self.service.store.conversations(self.uid)[0]['id']
        self.original=self.service.store.conversation(self.uid,self.root)
    def view(self):return self.w.view(self.uid,self.root)
    def stage(self,turn=1,kind='correction',text='私は予定よりも、引き受ける人の負担を先に確かめたい。',reason='無理なく続けたいから。',rid=None):
        v=self.view();self.w.stage(self.uid,self.root,v['version_id'],v['messages'][turn]['id'],kind,text,reason,rid or identifier())
        return next(e for e in reversed(self.view()['feedback']) if e['state']=='draft')
    def confirm(self,event):self.w.confirm(self.uid,self.root,[event['id']])
    def extend(self,rid=None):
        v=self.view();return self.w.generate(self.uid,self.root,v['version_id'],rid or identifier(),'extend')
    def test_draft_does_not_learn_and_duplicate_approval_has_one_event(self):
        first=self.stage(kind='affirmation');self.stage(kind='affirmation')
        self.assertEqual(len(self.view()['feedback']),1);self.assertEqual(self.service.store.evidence(self.uid),[])
        self.assertEqual(self.w.process(self.uid),dict(done=0,failed=0));self.w.cancel(self.uid,self.root,first['id'])
        self.assertEqual(self.view()['feedback'],[])
    def test_confirmation_is_idempotent_and_learning_uses_exact_approved_text(self):
        event=self.stage(kind='affirmation');self.confirm(event);self.confirm(event)
        self.w.process(self.uid);before=len(self.service.store.learning_history(self.uid));self.w.process(self.uid)
        self.assertEqual(len(self.service.store.learning_history(self.uid)),before)
        self.assertEqual(self.service.store.evidence(self.uid)[0]['text'],self.original['messages'][1]['text'])
        self.assertEqual(self.view()['feedback'][0]['rag_status'],'done')
    def test_affirmation_does_not_mechanically_increase_value_score(self):
        event=self.stage(kind='affirmation');self.confirm(event);engine=DemoEngine(self.service.store);analyze=engine.analyze
        def negative(s):
            e=analyze(s);e['assessments'][0]['importance']=-80;return e
        engine.analyze=negative
        with patch.object(self.service,'engine_factory',return_value=engine):self.w.process(self.uid)
        self.assertLess(next(p for p in self.service.store.profiles(self.uid) if p['value']=='安全')['score'],50)
    def test_correction_supersedes_conflicting_approval_but_keeps_history(self):
        a=self.stage(kind='affirmation');self.confirm(a);self.w.process(self.uid)
        b=self.stage();self.confirm(b);self.w.process(self.uid)
        self.assertEqual(len(self.service.store.es[self.uid]),2)
        self.assertEqual([e['text'] for e in self.service.store.evidence(self.uid)],[b['text']])
        self.assertEqual(self.view()['feedback_history'][0]['state'],'superseded')
        self.assertIn(a['source_id'],self.service.store.invalidated(self.uid))
    def test_abstract_repeated_text_is_accepted_but_bad_count_retries(self):
        for malformed in (False,True):
            with self.subTest(malformed=malformed):
                self.setUp();engine=DemoEngine(self.service.store)
                valid=dict(messages=[dict(speaker='opponent' if i%2==0 else 'avatar',text='そうだね。',referenced_memory_ids=[]) for i in range(6)])
                responses=[json.dumps(dict(messages=valid['messages'][:2])),json.dumps(valid)] if malformed else [json.dumps(valid)]
                engine.llm=Mock(side_effect=responses)
                with patch.object(self.service,'engine_factory',return_value=engine):result=self.extend()
                self.assertEqual(len(result['messages']),12);self.assertEqual(engine.llm.call_count,2 if malformed else 1)

    def test_extension_transmits_existing_conversation_once(self):
        engine=DemoEngine(self.service.store);calls=[]
        def model(prompt,**options):
            self.assertIn('検討している候補',prompt)
            self.assertIn('本人は対象価値観の典型例を演じる役ではありません',prompt)
            self.assertIn('まだ返事がない',prompt)
            calls.append(json.loads(prompt.rsplit('\n',1)[-1]))
            return engine.fake_llm(prompt,**options)
        engine.llm=Mock(side_effect=model)
        with patch.object(self.service,'engine_factory',return_value=engine):result=self.extend()
        payload=calls[-1]
        self.assertNotIn('previous_conversation',payload)
        self.assertNotIn('concrete_terms',payload.get('scene') or {})
        self.assertNotIn('introduce_example_explicitly',payload.get('scene') or {})
        self.assertEqual(len(payload['prefix']),6);self.assertEqual(len(result['messages']),12)
        before=json.dumps(dict(payload,previous_conversation=payload['prefix']),ensure_ascii=False)
        after=json.dumps(payload,ensure_ascii=False)
        print(json.dumps(dict(synthetic_extension_input_chars_before=len(before),after=len(after),saved=len(before)-len(after),llm_calls=engine.llm.call_count)))

    def test_extension_is_six_turns_and_request_is_idempotent(self):
        old=self.view();rid=identifier();new=self.extend(rid)
        self.assertEqual(len(new['messages']),12);self.assertEqual(new['messages'][:6],old['messages'])
        again=self.w.generate(self.uid,self.root,old['version_id'],rid,'extend')
        self.assertEqual(again['version_id'],new['version_id']);self.assertEqual(len(again['versions']),2)
        self.assertEqual(self.service.store.conversation(self.uid,self.root),self.original)
        self.assertEqual(len({m['id'] for m in new['messages']}),12)
    def test_revision_after_extension_does_not_retry_for_repeated_content(self):
        extended=self.extend();event=self.stage(turn=1);current=self.view();engine=DemoEngine(self.service.store)
        calls=[]
        def model(prompt,**options):
            payload=json.loads(prompt.rsplit('\n',1)[-1]);calls.append(payload)
            if len(calls)==1:
                # A valid 10-message response by count/order, but it starts the
                # original dialogue again instead of reacting to the correction.
                bad=[{k:m[k] for k in ('speaker','text','referenced_memory_ids')} for m in extended['messages'][:payload['count']]]
                return json.dumps(dict(messages=bad),ensure_ascii=False)
            return engine.fake_llm(prompt,**options)
        engine.llm=Mock(side_effect=model)
        with patch.object(self.service,'engine_factory',return_value=engine):
            revised=self.w.generate(self.uid,self.root,current['version_id'],identifier(),'revise',current['messages'][1]['id'])
        self.assertEqual(engine.llm.call_count,1)
        self.assertEqual(len(revised['messages']),12);self.assertEqual(revised['messages'][:2],extended['messages'][:2])
        self.assertEqual(calls[-1]['prefix'][1]['text'],event['text'])
        self.assertEqual([v['kind'] for v in revised['versions']],['original','extend','revise'])
        self.assertNotIn('previous_conversation',calls[-1]);self.assertEqual(calls[-1]['previous_suffix'],self.w.effective(self.uid,self.w.load(self.uid,self.root),dict(messages=extended['messages']))[2:])
    def test_extended_initial_corrections_preserve_versions_feedback_and_learning(self):
        for turn in (1,3,5):
            with self.subTest(turn=turn):
                self.service=demo_service();self.w=workspace(self.service);self.root=self.service.store.conversations(self.uid)[0]['id'];self.original=self.service.store.conversation(self.uid,self.root)
                initial=self.view();extended=self.extend();later=self.stage(turn=9,kind='affirmation');self.confirm(later);self.w.process(self.uid)
                audit=copy.deepcopy(self.service.store.learning_history(self.uid));event=self.stage(turn=turn,text=f'第{turn}発言の訂正です。まず相手の事情を確かめて判断したい。')
                before=copy.deepcopy(self.w.load(self.uid,self.root)['feedback']);current=self.view();engine=DemoEngine(self.service.store);inputs=[]
                def model(prompt,**options):
                    payload=json.loads(prompt.rsplit('\n',1)[-1]);inputs.append(payload);data=json.loads(engine.fake_llm(prompt,**options));data['messages'][0]['text']='訂正文を踏まえて、'+data['messages'][0]['text'];return json.dumps(data,ensure_ascii=False)
                engine.llm=model
                with patch.object(self.service,'engine_factory',return_value=engine):revised=self.w.generate(self.uid,self.root,current['version_id'],identifier(),'revise',current['messages'][turn]['id'])
                self.assertEqual(len(revised['messages']),12);self.assertEqual(revised['messages'][:turn+1],extended['messages'][:turn+1])
                self.assertEqual(inputs[0]['count'],11-turn);self.assertEqual(inputs[0]['prefix'][-1]['text'],event['text'])
                self.assertEqual(len({m['id'] for m in revised['messages']}),12)
                self.assertTrue(set(m['id'] for m in revised['messages'][turn+1:]).isdisjoint(m['id'] for m in extended['messages'][turn+1:]))
                self.assertEqual(self.w.load(self.uid,self.root)['feedback'],before);self.assertEqual(self.service.store.learning_history(self.uid),audit)
                self.assertEqual(self.w.view(self.uid,self.root,initial['version_id'])['messages'],initial['messages'])
                self.assertEqual(self.w.view(self.uid,self.root,extended['version_id'])['messages'],extended['messages'])
                self.assertTrue(any(e['id']==later['id'] for e in self.w.view(self.uid,self.root,extended['version_id'])['feedback']))
                self.assertFalse(any(e['id']==later['id'] for e in revised['feedback']))
                restored=Workspace(self.service,self.w.repo).view(self.uid,self.root);self.assertEqual(restored['messages'],revised['messages'])
    def test_repeated_content_does_not_trigger_quality_retry(self):
        extended=self.extend();self.stage();v=self.view();engine=DemoEngine(self.service.store)
        bad=dict(messages=[{k:m[k] for k in ('speaker','text','referenced_memory_ids')} for m in extended['messages'][:10]])
        engine.llm=Mock(return_value=json.dumps(bad,ensure_ascii=False))
        with patch.object(self.service,'engine_factory',return_value=engine):updated=self.w.generate(self.uid,self.root,v['version_id'],identifier(),'revise',v['messages'][1]['id'])
        self.assertEqual(engine.llm.call_count,1);self.assertEqual(updated['messages'][:2],extended['messages'][:2]);self.assertEqual(len(self.view()['versions']),3)
        self.assertEqual(self.view()['feedback'][0]['text'],v['feedback'][0]['text'])
    def test_opening_guard_catches_mid_tail_restarts_but_allows_short_acknowledgments(self):
        from my_avatar.workspace import validate_revision_opening
        opening=[dict(speaker='opponent',text='今日の旅行の宿、駅前と離れた宿のどちらにする？'),dict(speaker='avatar',text='移動する時間と予算を比べてから決めたい。')]
        replay=[dict(speaker=m['speaker'],text=m['text'].replace('、',' ').replace('？','')) for m in opening]
        with self.assertRaisesRegex(ValueError,'restarted'):validate_revision_opening([dict(speaker='opponent',text='別の条件も考えよう。'),dict(speaker='avatar',text='予定を確認したい。')]+replay,[opening])
        short=[dict(speaker='opponent',text='そう？'),dict(speaker='avatar',text='うん。')];validate_revision_opening(short,[short])
    def test_revision_once_per_correction_survives_reload_and_extension(self):
        a=self.stage();v=self.view();rid=identifier();mid=v['messages'][1]['id']
        revised=self.w.generate(self.uid,self.root,v['version_id'],rid,'revise',mid,correction_id=a['id'])
        self.assertEqual(revised['revision_uses'][a['id']]['status'],'done')
        self.assertEqual(self.w.generate(self.uid,self.root,v['version_id'],rid,'revise',mid)['version_id'],revised['version_id'])
        with self.assertRaises(WorkspaceConflict):self.w.generate(self.uid,self.root,revised['version_id'],identifier(),'revise',mid)
        extended=self.extend()
        with self.assertRaises(WorkspaceConflict):self.w.generate(self.uid,self.root,extended['version_id'],identifier(),'revise',mid)
        self.assertEqual(Workspace(self.service,self.w.repo).view(self.uid,self.root)['revision_uses'][a['id']]['status'],'done')
        b=self.stage(text='新しい訂正として、引き受ける条件を先に確認したい。')
        current=self.view();engine=DemoEngine(self.service.store)
        def varied(prompt,**kwargs):
            value=json.loads(engine.fake_llm(prompt,**kwargs));value['messages'][0]['text']+=' 条件を確認しよう。';return json.dumps(value)
        engine.llm=varied
        with patch.object(self.service,'engine_factory',return_value=engine):new=self.w.generate(self.uid,self.root,current['version_id'],identifier(),'revise',mid,correction_id=b['id'])
        self.assertEqual(new['revision_uses'][b['id']]['status'],'done')
    def test_compact_stage_does_not_read_learning_or_persona_or_run_analysis(self):
        v=self.view();mid=v['messages'][1]['id']
        with patch.object(self.service.store,'learning_history',side_effect=AssertionError('no history')),patch.object(self.service.store,'profiles',side_effect=AssertionError('no profiles')),patch.object(self.service.store,'evidence',side_effect=AssertionError('no evidence')),patch.object(self.service,'engine_factory',side_effect=AssertionError('no AI')):
            result=self.w.stage(self.uid,self.root,v['version_id'],mid,'affirmation','','',identifier(),compact=True)
        self.assertTrue(result['feedback_patch']);self.assertEqual(result['event']['state'],'draft');self.assertEqual(self.service.store.es[self.uid],[])
    def test_failed_revision_is_consumed_without_losing_originals(self):
        a=self.stage();v=self.view();engine=DemoEngine(self.service.store)
        with patch.object(engine,'structured',side_effect=RuntimeError('synthetic failure')),patch.object(self.service,'engine_factory',return_value=engine),self.assertRaises(RuntimeError):
            self.w.generate(self.uid,self.root,v['version_id'],identifier(),'revise',v['messages'][1]['id'])
        current=self.view();self.assertEqual(current['messages'],v['messages']);self.assertEqual(current['feedback'],v['feedback']);self.assertEqual(current['revision_uses'][a['id']]['status'],'failed')
        with self.assertRaises(WorkspaceConflict):self.w.generate(self.uid,self.root,v['version_id'],identifier(),'revise',v['messages'][1]['id'])
    def test_stale_correction_id_does_not_consume_new_correction(self):
        a=self.stage();b=self.stage(text='訂正文を変更した。');v=self.view()
        with self.assertRaises(WorkspaceConflict):self.w.generate(self.uid,self.root,v['version_id'],identifier(),'revise',v['messages'][1]['id'],correction_id=a['id'])
        self.assertNotIn(b['id'],self.view()['revision_uses'])
    def test_previous_revision_snapshot_restores_used_correction_without_rewriting(self):
        a=self.stage();v=self.view();new=self.w.generate(self.uid,self.root,v['version_id'],identifier(),'revise',v['messages'][1]['id'])
        data=self.w.load(self.uid,self.root);data.pop('revision_uses');data['versions'][-1].pop('revision_correction_id');self.w.repo.put(self.uid,self.root,data)
        self.assertEqual(self.view()['revision_uses'][a['id']]['status'],'done');self.assertNotIn('revision_uses',self.w.repo.get(self.uid,self.root))
    def test_added_utterance_can_be_corrected_and_approved(self):
        self.extend();a=self.stage(turn=7,kind='affirmation');self.confirm(a);self.w.process(self.uid)
        self.assertEqual(self.service.store.evidence(self.uid)[0]['source_id'],a['source_id'])
        b=self.stage(turn=9);self.confirm(b);self.w.process(self.uid)
        self.assertEqual(len(self.service.store.evidence(self.uid)),2)
    def test_revision_preserves_prefix_and_confirmed_correction(self):
        a=self.stage();self.confirm(a);old=self.view();engine=DemoEngine(self.service.store);original_structured=engine.structured;inputs=[]
        def structured(instruction,payload,*args,**kwargs):inputs.append((instruction,payload));return original_structured(instruction,payload,*args,**kwargs)
        engine.structured=structured
        with patch.object(self.service,'engine_factory',return_value=engine):
            new=self.w.generate(self.uid,self.root,old['version_id'],identifier(),'revise',old['messages'][1]['id'])
        self.assertEqual(new['messages'][:2],old['messages'][:2]);self.assertEqual(len(new['messages']),6)
        self.assertEqual(inputs[0][1]['prefix'][1]['text'],a['text']);self.assertIn('相手',inputs[0][0])
        self.assertEqual(self.w.view(self.uid,self.root,old['version_id'])['messages'],old['messages'])
    def test_later_evaluations_always_branch_and_stay_saved(self):
        a=self.stage();self.confirm(a);b=self.stage(turn=3,kind='affirmation');self.confirm(b);v=self.view()
        new=self.w.generate(self.uid,self.root,v['version_id'],identifier(),'revise',v['messages'][1]['id'],False)
        old=self.w.view(self.uid,self.root,v['version_id'])
        self.assertEqual(len(old['messages']),6);self.assertTrue(any(e['id']==b['id'] for e in old['feedback']))
        self.assertFalse(any(e['message_id']==b['message_id'] for e in new['feedback']))
    def test_failed_generation_keeps_versions_and_feedback_then_can_retry(self):
        a=self.stage();self.confirm(a);old=self.view();engine=DemoEngine(self.service.store);rid=identifier()
        with patch.object(engine,'structured',side_effect=RuntimeError('synthetic generation failure')),patch.object(self.service,'engine_factory',return_value=engine):
            with self.assertRaises(RuntimeError):self.extend(rid)
        self.assertEqual(self.view(),old);self.extend(rid)
        with self.assertRaises(WorkspaceConflict):self.w.generate(self.uid,self.root,old['version_id'],identifier(),'extend')
    def test_rag_failure_resumes_without_duplicate_analysis_or_updates(self):
        a=self.stage();self.confirm(a);engine=DemoEngine(self.service.store);engine.rag_save=Mock(side_effect=RuntimeError('synthetic'))
        with patch.object(self.service,'engine_factory',return_value=engine):self.w.process(self.uid)
        first=len(self.service.store.learning_history(self.uid));e=self.view()['feedback'][0]
        self.assertEqual((e['analysis_status'],e['rag_status']),('done','failed'))
        self.w.process(self.uid);self.assertEqual(len(self.service.store.learning_history(self.uid)),first)
        self.assertEqual(self.view()['feedback'][0]['rag_status'],'done')
    def test_workspace_restores_from_repository_and_foreign_owner_is_denied(self):
        self.stage();self.extend();restored=Workspace(self.service,self.w.repo)
        self.assertEqual(restored.view(self.uid,self.root),self.view())
        with api_identity('P9002'),self.assertRaises(PermissionError):restored.view(self.uid,self.root)
    def test_legacy_correction_is_confirmed_not_queued_again(self):
        rid=identifier();self.service.correct(self.uid,self.root,1,'既存の確定済み訂正','以前の理由',rid)
        self.assertEqual(self.view()['feedback'][0]['state'],'confirmed')
        self.assertFalse(any(e['state']=='draft' for e in self.view()['feedback']))
        self.assertEqual(self.w.process(self.uid),dict(done=0,failed=0))

    def test_price_content_is_not_a_technical_retry_condition(self):
        row=next(r for r in self.service.store.convs[self.uid] if r['id']==self.root)
        row['messages'][0]['text']='駅前の宿は一人8,000円高い。'
        row['generation_metadata']['scene']=dict(source_kind='hypothetical',concrete_terms=['宿','駅前'])
        a=self.stage();self.confirm(a);v=self.view();engine=DemoEngine(self.service.store)
        bad=dict(messages=[dict(speaker='opponent' if i%2==0 else 'avatar',text='離れた宿なら5,000円安いよ。' if i==0 else '宿の条件を確認して決めよう。',referenced_memory_ids=[]) for i in range(4)])
        good=copy.deepcopy(bad);good['messages'][0]['text']='駅前は8,000円高いけど、歩かずに済むよ。'
        engine.llm=Mock(side_effect=[json.dumps(bad),json.dumps(good)])
        with patch.object(self.service,'engine_factory',return_value=engine):new=self.w.generate(self.uid,self.root,v['version_id'],identifier(),'revise',v['messages'][1]['id'])
        self.assertEqual(engine.llm.call_count,1);self.assertEqual(new['messages'][2]['text'],bad['messages'][0]['text'])

    def test_saved_draft_can_update_context_without_learning(self):
        a=self.stage();v=self.view();engine=DemoEngine(self.service.store);captured=[];structured=engine.structured
        def record(instruction,payload,*args,**kwargs):captured.append(payload);return structured(instruction,payload,*args,**kwargs)
        engine.structured=record
        with patch.object(self.service,'engine_factory',return_value=engine):new=self.w.generate(self.uid,self.root,v['version_id'],identifier(),'revise',v['messages'][1]['id'])
        self.assertEqual(captured[0]['prefix'][1]['text'],a['text']);self.assertTrue(captured[0]['saved_drafts_are_context_only_not_learning_evidence'])
        self.assertEqual(self.service.store.evidence(self.uid),[]);self.assertEqual(new['feedback'][0]['state'],'draft')

    def test_legacy_correction_arriving_during_generation_is_protected(self):
        v=self.view();engine=DemoEngine(self.service.store);structured=engine.structured
        def racing(instruction,payload,*args,**kwargs):
            value=structured(instruction,payload,*args,**kwargs)
            self.service.correct(self.uid,self.root,5,'後から確定した本人の訂正','本人の理由',identifier())
            return value
        engine.structured=racing
        with patch.object(self.service,'engine_factory',return_value=engine),self.assertRaises(WorkspaceConflict):self.extend()
        self.assertEqual(len(self.view()['versions']),1);self.assertEqual(len(self.service.store.corrections(self.uid)),1)
