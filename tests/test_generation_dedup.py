"""Synthetic request-local reuse and prompt duplication regressions."""
import json,time,unittest
from unittest.mock import Mock,patch
from test_my_avatar import MemoryStore
from my_avatar.engine import AvatarEngine
from my_avatar.generation_scope import generation_scope

class GenerationReuseTests(unittest.TestCase):
    def test_different_topics_keep_searches_but_share_only_request_reads(self):
        store=MemoryStore();store.confirmed_values=Mock(return_value=[])
        engine=AvatarEngine(store,rag_search=Mock(return_value={'result':{'hits':[]}}))
        with patch('database.get_user',return_value={'big5':{}}) as profile,patch('database.get_speech_style',return_value={'preset_id':'neutral'}) as style,patch.object(store,'evidence',wraps=store.evidence) as evidence:
            baseline=[engine.persona('P1',q) for q in ('最近の興味・判断基準','ニュース題名')]
            self.assertEqual(profile.call_count,2);profile.reset_mock();style.reset_mock();evidence.reset_mock();engine.rag_search.reset_mock()
            @generation_scope
            def request():
                a=engine.persona('P1','最近の興味・判断基準');b=engine.persona('P1','ニュース題名')
                again=engine.persona('P1','ニュース題名');again['profile']['mutated']=True
                self.assertNotIn('mutated',engine.persona('P1','ニュース題名')['profile'])
                return [a,b]
            self.assertEqual(request(),baseline)
            self.assertEqual(profile.call_count,1);self.assertEqual(style.call_count,1);self.assertEqual(evidence.call_count,1)
            self.assertEqual(engine.rag_search.call_count,2)
            profile.return_value={'big5':{},'new_learning':'fresh'}
            self.assertEqual(request()[0]['profile']['new_learning'],'fresh');self.assertEqual(profile.call_count,2)
    def test_scope_is_cleared_after_failure_and_separates_users(self):
        store=MemoryStore();store.confirmed_values=Mock(return_value=[])
        engine=AvatarEngine(store,rag_search=lambda *a,**k:{'result':{'hits':[]}})
        @generation_scope
        def failed():engine.persona('P1','topic');raise RuntimeError('synthetic')
        with patch('database.get_user',side_effect=lambda uid:{'user':uid}),patch('database.get_speech_style',return_value={'preset_id':'neutral'}):
            with self.assertRaises(RuntimeError):failed()
            @generation_scope
            def request():return [engine.persona(u,'topic')['profile']['user'] for u in ('P1','P2')]
            self.assertEqual(request(),['P1','P2'])

    def test_synthetic_persona_timing_and_read_counts(self):
        store=MemoryStore();store.confirmed_values=Mock(return_value=[])
        engine=AvatarEngine(store,rag_search=Mock(return_value={'result':{'hits':[]}}))
        methods=('evidence','corrections','legacy_sources','profiles','confirmed_values')
        from contextlib import ExitStack
        with ExitStack() as stack:
            reads={name:stack.enter_context(patch.object(store,name,wraps=getattr(store,name))) for name in methods}
            profile=stack.enter_context(patch('database.get_user',return_value={'big5':{}}))
            style=stack.enter_context(patch('database.get_speech_style',return_value={'preset_id':'neutral'}))
            def pair():return [engine.persona('P1',q) for q in ('general','article')]
            metrics=[]
            for fn in (pair,generation_scope(pair)):
                for m in [*reads.values(),profile,style,engine.rag_search]:m.reset_mock()
                started=time.perf_counter()
                for _ in range(50):fn()
                metrics.append(dict(mean_ms=(time.perf_counter()-started)*1000/50,reads_per_generation={k:v.call_count/50 for k,v in reads.items()},profile_reads=profile.call_count/50,speech_reads=style.call_count/50,rag_searches=engine.rag_search.call_count/50))
            self.assertTrue(all(v==1 for v in metrics[1]['reads_per_generation'].values()))
            print(json.dumps(dict(synthetic_only=True,no_real_db_or_llm=True,before=metrics[0],after=metrics[1])))
