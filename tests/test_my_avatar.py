"""External DB/API-free My Avatar contracts and failure recovery tests."""
import copy
import json
import unittest
from contextlib import nullcontext
from datetime import datetime, timezone
from unittest.mock import Mock, patch
from my_avatar.domain import (VALUES, LearningConfig, calculate, choose_growth, day_jst,
    recommendation_score, unique_evidence, validate_dialogue)
from my_avatar.engine import AvatarEngine, ANALYSIS, DIALOGUE, check_schema
from my_avatar.store import AvatarStore


def assessment(value='自主性', importance=80, **extra):
    return dict(value=value,relevance=100,importance=importance,situation='仕事の選択',reason='自分で選びたい',
                priority='',exception='',uncertainty=0,interpretation='自分の裁量を重視する可能性',unknown='収入との優先順位',**extra)


def source(sid='one', text='自分で選びたい', **extra):
    return dict(source_id=sid,origin_id=sid,text=text,reason='',confirmed=True,assessments=[assessment()],**extra)


def dialogue(mode='daily', target=None):
    return dict(conversation_title='働き方の選択',conversation_mode=mode,topic_summary='裁量と安定',topic_source_ids=['n1'],
        opponent_profile=dict(name='架空の研究者',role='職場の制度を考えるAI',stance='安定も大切'),target_value_type=target,
        messages=[dict(turn_index=i,speaker='opponent' if i%2==0 else 'avatar',text='発言'+str(i),referenced_memory_ids=['m1']) for i in range(6)],
        generation_metadata=dict(persona_version='v1'))


def analysis(value='自主性'):
    return dict(assessments=[assessment(value)],judgment_criteria=['裁量を重視'],experiences_knowledge=[],individual_values=[],speech_style=[],summary='自分で選べることを重視すると理解しました。')


class MemoryStore:
    """Functional injected storage for orchestration tests; no external persistence."""
    def __init__(self):
        self.es=[]; self.ps=[]; self.cs=[]; self.js={}; self.convs=[]; self.legacy=[]; self.updated=[]
    def exclusive(self,uid): return nullcontext()
    def profiles(self,uid): return copy.deepcopy(self.ps)
    def evidence(self,uid): return copy.deepcopy(self.es)
    def legacy_sources(self,uid): return copy.deepcopy(self.legacy)
    def confirmed_values(self,uid): return []
    def initialize(self,uid,config):
        if not self.ps: self.ps=[calculate([],v,config=config) for v in VALUES]
    def learn(self,uid,e,config,metadata):
        if any(r['origin_id']==e['origin_id'] for r in self.es): return False
        self.es.append(copy.deepcopy(e));self.updated.append(metadata)
        self.ps=[calculate(self.es,v,config=config) for v in VALUES];return True
    def corrections(self,uid,cid=None): return [r for r in self.cs if cid is None or r['conversation_id']==cid]
    def conversation(self,uid,cid): return next(c for c in self.convs if c['id']==cid)
    def conversations(self,uid,limit=60): return self.convs[:limit]
    def daily(self,uid,day): return next((c for c in self.convs if c.get('daily_date')==day),None)
    def job(self,uid,kind,key,status,result=None):
        old=self.js.get((kind,key),{})
        self.js[kind,key]=dict(kind=kind,key=key,status=status,result=result or old.get('result'),attempts=old.get('attempts',0)+1)
    def jobs(self,uid): return list(copy.deepcopy(self.js).values())
    def save_conversation(self,uid,payload,snapshot,day=None):
        row=dict(payload,id='conv'+str(len(self.convs)),persona_snapshot=snapshot,daily_date=day)
        self.convs.append(row);return row


class SchwartzTests(unittest.TestCase):
    def test_ten_neutral_initial_values(self):
        self.assertEqual(len(set(VALUES)),10)
        for v in VALUES:
            p=calculate([],v);self.assertEqual((p['score'],p['learning']),(50,0))
    def test_weighted_formula(self):
        self.assertEqual(calculate([source()],'自主性')['score'],round(50+8000/105/2,2))
    def test_negative_evidence_can_lower_score(self):
        row=source();row['assessments'][0]['importance']=-80
        self.assertLess(calculate([row],'自主性')['score'],50)
    def test_zero_prior_weight_safe(self):
        self.assertEqual(calculate([],'自主性',config=LearningConfig(prior_weight=0))['score'],50)
    def test_evidence_reduces_prior_influence(self):
        initial=calculate([],'自主性',prior=-100)['score']
        learned=calculate([source()],'自主性',prior=-100)['score']
        self.assertEqual(initial,0);self.assertGreater(learned,80)
    def test_prior_not_learning(self):
        self.assertEqual(calculate([],'安全',prior=100)['learning'],0)
    def test_same_origin_once(self):
        a=source();b=source('two','違う表記でも同じ原本');b['origin_id']=a['origin_id']
        self.assertEqual(len(unique_evidence([a,b])),1)
    def test_similar_text_once(self):
        a=source();b=source('two','自分で 選びたい')
        self.assertEqual(calculate([a,b],'自主性'),calculate([a],'自主性'))
    def test_unconfirmed_ai_never_learns(self):
        row=source();row['confirmed']=False
        self.assertEqual(calculate([row],'自主性')['learning'],0)
    def test_unrelated_value_neutral(self):
        self.assertEqual(calculate([source()],'安全')['score'],50)
    def test_qdc_formula(self):
        p=calculate([source()],'自主性')
        self.assertEqual(p['q'],12.5);self.assertEqual(p['d'],20)
        self.assertEqual(p['c'],4.17);self.assertEqual(p['learning'],12.25)
    def test_uncertainty_is_separate_from_learning(self):
        row=source();before=calculate([row],'自主性')['learning']
        row['assessments'][0]['uncertainty']=80
        self.assertEqual(calculate([row],'自主性')['learning'],before)
        self.assertEqual(calculate([row],'自主性')['uncertainty'],80)
    def test_diversity_and_specificity(self):
        a=source();b=source('two','家族の休日は皆の予定を確認する')
        b['assessments'][0].update(situation='家庭の休日',reason='家族',priority='皆の予定',exception='休日')
        self.assertGreater(calculate([a,b],'自主性')['learning'],calculate([a],'自主性')['learning'])
        same_answer=source('three');same_answer['reason']='家族の介護の都合で勤務時間を調整する必要がある場合には、収入より時間を自分で決めることを優先したい。'
        self.assertEqual(len(unique_evidence([a,same_answer])),2)
    def test_invalid_numeric_values_rejected(self):
        for v in (True,float('nan'),float('inf'),101,-1):
            row=source();row['assessments'][0]['relevance']=v
            with self.subTest(v=v),self.assertRaises(ValueError): calculate([row],'自主性')
    def test_growth_lowest_learning(self):
        profiles=[dict(value=v,learning=90 if v!='伝統' else 0) for v in VALUES]
        self.assertEqual(choose_growth(profiles),'伝統')
    def test_growth_avoids_repeated_uncorrected_target(self):
        self.assertNotEqual(choose_growth([],['自主性']*5),'自主性')
        profiles=[dict(value=v,learning=0 if v=='自主性' else 95) for v in VALUES]
        self.assertNotEqual(choose_growth(profiles,['自主性']*2),'自主性')
    def test_recommendation_weights(self):
        self.assertEqual(recommendation_score(dict(interest=100,timeliness=0,discussion=0,freshness=0,relevance=0)),35)
    def test_jst_midnight(self):
        self.assertEqual(day_jst(datetime(2026,12,8,14,59,tzinfo=timezone.utc)),'2026-12-08')
        self.assertEqual(day_jst(datetime(2026,12,8,15,tzinfo=timezone.utc)),'2026-12-09')
        with self.assertRaises(ValueError):day_jst(datetime(2026,12,8))


class StructuredTests(unittest.TestCase):
    def test_valid_six_turns(self):
        check_schema(dialogue(),DIALOGUE);validate_dialogue(dialogue(),['n1'],['m1'])
    def test_invalid_dialogues(self):
        changes=[lambda d:d['messages'].pop(),lambda d:d['messages'][0].update(speaker='avatar'),
                 lambda d:d['messages'][1].update(text=' '),lambda d:d.update(topic_source_ids=['unknown']),
                 lambda d:d['messages'][2].update(referenced_memory_ids=['other-user']),
                 lambda d:d['messages'][2].update(turn_index=1),lambda d:d.update(conversation_title=''),
                 lambda d:d.update(conversation_mode='growth')]
        for mutate in changes:
            d=dialogue();mutate(d)
            with self.subTest(d=d),self.assertRaises(ValueError):validate_dialogue(d,['n1'],['m1'])
    def test_schema_rejects_extra_and_missing(self):
        for d in (dict(dialogue(),injected=True),{k:v for k,v in dialogue().items() if k!='messages'}):
            with self.assertRaises(ValueError):check_schema(d,DIALOGUE)
    def test_retry_invalid_json_then_success(self):
        call=Mock(side_effect=['bad',json.dumps(dialogue())]);e=AvatarEngine(MemoryStore(),llm=call,config=LearningConfig())
        with patch('my_avatar.engine.time.sleep'):
            self.assertEqual(e.structured('test',{},DIALOGUE)['conversation_title'],'働き方の選択')
        self.assertEqual(call.call_count,2)
    def test_bounded_retries(self):
        call=Mock(side_effect=RuntimeError('secret payload'));e=AvatarEngine(MemoryStore(),llm=call,config=LearningConfig())
        with patch('my_avatar.engine.time.sleep'),self.assertRaisesRegex(RuntimeError,'保存済みデータ'):
            e.structured('test',{},DIALOGUE)
        self.assertEqual(call.call_count,3)
    def test_analysis_quotes_must_be_from_user(self):
        data=analysis();data['assessments'][0]['exception']='AIが創作した理由'
        call=Mock(return_value=json.dumps(data));e=AvatarEngine(MemoryStore(),llm=call,config=LearningConfig())
        with patch('my_avatar.engine.time.sleep'),self.assertRaises(RuntimeError):e.analyze(source())
    def test_analysis_rejects_unconfirmed(self):
        call=Mock();e=AvatarEngine(MemoryStore(),llm=call,config=LearningConfig())
        row=source();row['confirmed']=False
        with self.assertRaises(ValueError):e.analyze(row)
        call.assert_not_called()


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.s=MemoryStore();self.call=Mock(return_value=json.dumps(analysis()))
        self.rag=Mock();self.e=AvatarEngine(self.s,llm=self.call,rag_save=self.rag,config=LearningConfig())
    def correction(self):
        conv=dict(dialogue('growth','伝統'),id='c1');self.s.convs.append(conv)
        result=analysis()
        target=assessment('伝統');target.update(relevance=0,importance=0,reason='',interpretation='伝統については判断材料不足。')
        result['assessments'].append(target)
        result['target_review']=dict(value='伝統',status='insufficient',explanation='自分で選ぶ発言だけでは伝統への態度は不明。')
        self.call.return_value=json.dumps(result)
        self.s.cs.append(dict(id='r1',conversation_id='c1',text='自分で選びたい',reason='',turn_index=1))
        for kind in ('analysis','rag'):self.s.job('P1',kind,'r1','pending')
    def test_target_value_does_not_constrain_learning(self):
        self.correction();self.e.process_corrections('P1')
        self.assertGreater(next(p for p in self.s.ps if p['value']=='自主性')['score'],50)
        self.assertEqual(next(p for p in self.s.ps if p['value']=='伝統')['learning'],0)
        self.assertEqual(self.s.es[0]['analysis']['target_review']['status'],'insufficient')
        self.assertEqual(self.s.convs[0]['messages'],dialogue()['messages'])
        self.assertEqual(self.rag.call_args.args[2],'avatar_correction')
        self.assertEqual(self.rag.call_args.args[4]['avatar_correction_id'],'r1')
        self.assertEqual(self.rag.call_args.args[4]['turn_index'],1)
    def test_analysis_failure_preserves_original_and_retries(self):
        self.correction();self.call.side_effect=RuntimeError('failure')
        with patch('my_avatar.engine.time.sleep'):self.e.process_corrections('P1')
        self.assertEqual(self.s.cs[0]['text'],'自分で選びたい');self.assertEqual(self.s.js['analysis','r1']['status'],'failed')
        self.call.side_effect=None;self.e.process_corrections('P1')
        self.assertEqual(self.s.js['analysis','r1']['status'],'done');self.assertEqual(len(self.s.es),1)
    def test_rag_failure_does_not_rollback_learning(self):
        self.correction();self.rag.side_effect=RuntimeError('network')
        self.e.process_corrections('P1');self.assertEqual(len(self.s.es),1)
        self.assertEqual(self.s.js['rag','r1']['status'],'failed')
        self.rag.side_effect=None;self.e.process_corrections('P1')
        self.assertEqual(self.call.call_count,1);self.assertEqual(self.s.js['rag','r1']['status'],'done')
    def test_job_retry_after_learning_reuses_analysis(self):
        self.correction();self.e.process_corrections('P1');self.s.job('P1','analysis','r1','running')
        self.e.process_corrections('P1');self.assertEqual(self.call.call_count,1);self.assertEqual(len(self.s.es),1)
    def test_multiple_corrections(self):
        self.correction();self.s.cs.append(dict(id='r2',conversation_id='c1',text='自分で選びたい',reason='',turn_index=3))
        for kind in ('analysis','rag'):self.s.job('P1',kind,'r2','pending')
        self.e.process_corrections('P1');self.assertEqual(len(self.s.es),2)
        self.assertEqual(next(p for p in self.s.ps if p['value']=='自主性')['learning'],12.25)
    def test_backfill_dry_run_no_calls_or_writes(self):
        self.s.legacy=[source()];report=self.e.backfill('P1')
        self.assertEqual(report['pending'],1);self.assertFalse(self.s.es);self.call.assert_not_called()
    def test_backfill_seventeen_users_idempotent(self):
        for i in range(17):
            s=MemoryStore();s.legacy=[source()]
            e=AvatarEngine(s,llm=self.call,config=LearningConfig())
            self.assertEqual(e.backfill('P'+str(i),False)['succeeded'],1)
            self.assertEqual(e.backfill('P'+str(i),False)['pending'],0)
            self.assertEqual(len(s.ps),10)
    def test_daily_saved_result_no_llm(self):
        row=dict(dialogue(),id='c1',daily_date='2026-12-09');self.s.convs.append(row)
        self.assertEqual(self.e.generate('P1',day='2026-12-09'),row);self.call.assert_not_called()
    def test_generation_saves_before_returns(self):
        from tests.test_avatar_news_story import news_fixture
        data=news_fixture(dict(mode='daily',news_ids=['n1'],memory_ids=['m1']));self.call.return_value=json.dumps(data)
        with patch.object(self.e,'persona',return_value=dict(version='v1',retrieved_memories=[dict(id='m1')])), \
             patch.object(self.e,'topic',return_value=(dict(id='n1',title='図書館',summary='図書館の日曜閉館を18時に延長',category='暮らし'),['n1'])):
            result=self.e.generate('P1')
        self.assertEqual(len(self.s.convs),1);self.assertEqual(result,self.s.convs[0])
        self.assertEqual(self.call.call_count,1)
    def test_no_correction_does_not_learn(self):
        self.e.process_corrections('P1');self.assertFalse(self.s.es);self.call.assert_not_called()
    def test_suggestions_never_learn(self):
        self.correction();self.call.return_value=json.dumps(dict(suggestions=['候補1','候補2']))
        with patch.object(self.e,'persona',return_value={}):self.e.suggestions('P1','c1',1)
        self.assertFalse(self.s.es);self.assertFalse(self.s.updated)
    def test_rag_uses_only_own_current_confirmed_originals(self):
        self.s.legacy=[source('legacy:one')]
        response={'result':{'hits':[
            dict(id='good',fields=dict(user_id='P1',correction_id='one',text='古いAI生成文')),
            dict(id='bad',fields=dict(user_id='P2',correction_id='one',text='他人の秘密')),
            dict(id='unconfirmed',fields=dict(user_id='P1',correction_id='missing',text='未確認'))]}}
        self.e.rag_search=lambda *a,**k:response
        with patch('database.get_user',return_value={'big5':{}}),patch('database.get_speech_style',return_value={'preset_id':'neutral'}):
            persona=self.e.persona('P1','テーマ')
        self.assertEqual([m['id'] for m in persona['retrieved_memories']],['good'])
        self.assertEqual(persona['retrieved_memories'][0]['text'],'自分で選びたい')
        self.assertNotIn('assessments',persona['confirmed_originals'][0])
    def test_failed_analysis_original_available_to_next_generation(self):
        self.correction()
        with patch('database.get_user',return_value={'big5':{}}),patch('database.get_speech_style',return_value={'preset_id':'neutral'}):
            self.e.rag_search=Mock(side_effect=RuntimeError('offline'))
            persona=self.e.persona('P1','テーマ')
        self.assertEqual(persona['confirmed_originals'][0]['text'],'自分で選びたい')
        self.assertEqual(persona['rag_status'],'unavailable')
    def test_duplicate_learning_text_does_not_hide_retrieved_source_id(self):
        self.s.cs=[dict(id='r1',text='同じ本人の訂正文',reason='同じ本人の理由'),
                   dict(id='r2',text='同じ本人の訂正文',reason='同じ本人の理由')]
        self.e.rag_search=Mock(return_value={'result':{'hits':[dict(id='avatar:r2',fields=dict(user_id='P1',source_id='avatar:r2'))]}})
        with patch('database.get_user',return_value={'big5':{}}),patch('database.get_speech_style',return_value={'preset_id':'neutral'}):
            persona=self.e.persona('P1','テーマ')
        self.assertEqual(len(persona['confirmed_originals']),1)
        self.assertEqual(persona['retrieved_memories'][0]['id'],'avatar:r2')
        self.assertEqual(persona['retrieved_memories'][0]['reason'],'同じ本人の理由')
    def test_ranking_penalizes_repeated_news(self):
        news=[dict(news_id='a',title='繰り返し',category='同じ'),dict(news_id='b',title='新しい話題',category='別')]
        scores=[dict(id=i,interest=80,timeliness=80,discussion=80,freshness=80,relevance=80) for i in ('a','b')]
        history=[dict(conversation_title='以前',topic_source_ids=['a'],generation_metadata={'category':'同じ'})]
        with patch('database.get_daily_news',return_value=news),patch('database.get_selected_news_history',return_value=[]), \
             patch.object(self.e,'structured',return_value={'scores':scores}):
            topic,ids=self.e.topic('P1',{'profile':{}},history)
        self.assertEqual(ids,['b'])


class BoundaryTests(unittest.TestCase):
    def test_shared_persona_permission_does_not_grant_avatar_access(self):
        store=AvatarStore(Mock())
        with patch('access_control.require_owner'),patch('access_control.in_web_session',return_value=True),patch('access_control.actor',return_value='P1'):
            with self.assertRaises(PermissionError):store.profiles('P2')
        store.db.connection.assert_not_called()
    def test_only_avatar_turns_correctable(self):
        store=AvatarStore(Mock())
        with patch.object(store,'conversation',return_value=dialogue()):
            for turn in (0,2,4,6,True):
                with self.subTest(turn=turn),self.assertRaises(ValueError):store.save_correction('P1','c',turn,'訂正','','00000000-0000-4000-8000-000000000001')
        store.db.transaction.assert_not_called()
    def test_store_uses_existing_guarded_backend(self):
        from postgres_storage import PostgresDatabase
        self.assertIsInstance(AvatarStore().db,PostgresDatabase)
    def test_legacy_sources_exclude_ai_and_deduplicate_origin(self):
        db=Mock();db.records.return_value=[]
        store=AvatarStore(db)
        rows=[dict(individual_value_id='v1',correction_id='c1',confirmation_status='confirmed',value_text='本人確認済み'),
              dict(individual_value_id='v2',correction_id='c2',confirmation_status='candidate',value_text='AI仮説')]
        root=dict(c1=dict(user_corrected_text='本人原文',has_user_correction=True))
        db.current_values.return_value=rows
        with patch('correction_types.effective_corrections',return_value=root),patch('value_store.ValueStore.rows',return_value=rows):
            result=store.legacy_sources('P1')
        self.assertEqual(len(result),1);self.assertEqual(result[0]['text'],'本人原文')


if __name__=='__main__':unittest.main()
