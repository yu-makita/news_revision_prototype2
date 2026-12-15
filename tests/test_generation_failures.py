"""Synthetic generation failures preserve originals and expose only safe codes."""
import copy,io,json,unittest,uuid
from contextlib import redirect_stdout
from unittest.mock import Mock,patch
from access_control import api_identity
from failure_diagnostics import ProcessingFailure,failure_code,log_failure
from my_avatar.engine import AvatarEngine,DIALOGUE,generation_transport_schema
from my_avatar.domain import LearningConfig,validate_dialogue,day_jst
from my_avatar.pwa_demo import demo_service,DemoEngine
from my_avatar.demo_dialogues import free_growth_fixture
from my_avatar.pwa_batch import run_selected,main

class ApiFailure(RuntimeError):
    def __init__(self,code):super().__init__('SECRET api_key=private and personal prompt');self.code=code

class FailureDiagnosticsTests(unittest.TestCase):
    def test_provider_codes_survive_sanitizing_wrapper_without_text(self):
        for status,code in ((401,'model_auth_failed'),(403,'model_auth_failed'),(404,'model_not_found'),(429,'model_rate_limited'),(503,'model_unavailable'),(400,'model_request_invalid')):
            try:
                try:raise ApiFailure(status)
                except Exception:raise RuntimeError('sanitized') from None
            except Exception as exc:self.assertEqual(failure_code(exc),code)
        self.assertEqual(failure_code(RuntimeError('SECRET')),'generation_failed')

    def test_logs_never_contain_exception_or_unknown_fields(self):
        with self.assertLogs('shovelme.generation',level='ERROR') as captured:
            log_failure('SECRET',stage='SECRET',slot=2,mode='extra')
        text=''.join(captured.output)
        self.assertNotIn('SECRET',text);self.assertIn('generation_failed',text)
        self.assertIn('"failed_slot": 2',text)

    def test_sql_and_technical_errors_are_distinct(self):
        error=RuntimeError('SECRET');error.sqlstate='42703'
        self.assertEqual(failure_code(error),'database_schema_missing')
        self.assertEqual(failure_code(ValueError('Unknown memory reference')),'memory_reference_invalid')
        self.assertEqual(failure_code(ValueError('Candidate scoring incomplete')),'news_ranking_incomplete')
        self.assertEqual(failure_code(RuntimeError('Geminiの応答が出力上限で中断されました。再試行してください。')),'model_output_limit')

    def test_permanent_provider_error_does_not_repeat_request(self):
        for status in (400,401,403,404):
            llm=Mock(side_effect=ApiFailure(status));engine=AvatarEngine(store=Mock(),llm=llm,config=LearningConfig())
            with self.assertRaises(ProcessingFailure) as failure:engine.structured('synthetic',{},DIALOGUE)
            self.assertEqual(failure.exception.error_code,failure_code(ApiFailure(status)))
            self.assertNotIn('SECRET',str(failure.exception));self.assertEqual(llm.call_count,1)

    def test_transient_provider_error_remains_bounded(self):
        llm=Mock(side_effect=ApiFailure(429));engine=AvatarEngine(store=Mock(),llm=llm,config=LearningConfig())
        with patch('my_avatar.engine.time.sleep'),self.assertRaises(ProcessingFailure) as failure:engine.structured('synthetic',{},DIALOGUE)
        self.assertEqual(llm.call_count,3);self.assertEqual(failure.exception.error_code,'model_rate_limited')

    def test_reference_schema_is_request_scoped_and_does_not_modify_shared_schema(self):
        before=copy.deepcopy(DIALOGUE)
        for mid,nid in [('memory-a','news-a'),('memory-b','news-b')]:
            wire=generation_transport_schema(DIALOGUE,dict(memory_ids=[mid],news_ids=[nid],mode='extra',target=None))
            self.assertEqual(wire['properties']['messages']['items']['properties']['referenced_memory_ids']['items']['enum'],[mid])
            self.assertEqual(wire['properties']['topic_source_ids']['items']['enum'],[nid])
            self.assertEqual(wire['properties']['conversation_mode']['enum'],['extra'])
            self.assertEqual(wire['properties']['target_value_type'],dict(type='null'))
        self.assertEqual(DIALOGUE,before)

    def test_ranking_reserves_output_room_without_omitting_candidates(self):
        for count,budget in ((20,6000),(45,10000)):
            news=[dict(news_id=str(uuid.uuid4()),title='synthetic',summary='synthetic',category='test') for _ in range(count)]
            engine=AvatarEngine(store=Mock(),config=LearningConfig())
            def score(instruction,payload,schema,validate,**options):
                self.assertEqual(len(payload['candidates']),count)
                self.assertEqual(options['max_completion_tokens'],budget)
                result=dict(scores=[dict(id=n['news_id'],interest=50,timeliness=50,discussion=50,freshness=50,relevance=50) for n in news])
                validate(result)
                return result
            with patch('database.get_daily_news',return_value=news),patch('database.get_selected_news_history',return_value=[]),patch.object(engine,'structured',side_effect=score):
                chosen,ids=engine.topic('synthetic',dict(profile={}),[])
            self.assertEqual(ids,[news[0]['news_id']])

    def test_invalid_references_retry_without_saving_any_partial_output(self):
        row=free_growth_fixture('権力',['memory-a']);valid={k:row[k] for k in DIALOGUE['properties']}
        invalid=copy.deepcopy(valid);invalid['messages'][1]['referenced_memory_ids']=['source-id']
        llm=Mock(side_effect=[json.dumps(invalid),json.dumps(valid)])
        engine=AvatarEngine(store=Mock(),llm=llm,config=LearningConfig())
        with patch('my_avatar.engine.time.sleep'):
            result=engine.structured('synthetic',dict(memory_ids=['memory-a'],news_ids=[]),DIALOGUE,lambda data:validate_dialogue(data,[],['memory-a'],'growth','権力'))
        self.assertEqual(result,valid);self.assertEqual(llm.call_count,2);engine.store.save_conversation.assert_not_called()

    def test_partial_job_failure_reports_second_slot_and_retry_reuses_first(self):
        service=demo_service();rid=str(uuid.uuid4());engine=DemoEngine(service.store);calls=0
        def generate(*args,**kwargs):
            nonlocal calls
            calls+=1
            if calls==2:raise ApiFailure(429)
            return engine.generate(*args,**kwargs)
        with api_identity(admin=True):
            service.enqueue('P9002',day_jst(),'daily',rid,'synthetic')
            with patch.object(service,'engine_factory',return_value=Mock(generate=generate)):
                failed=service.run_request(rid)
            self.assertEqual(failed['status'],'failed')
            self.assertEqual(failed['result'],dict(error_code='model_rate_limited',failed_slot=2,mode='extra'))
            first=copy.deepcopy(service.store.convs['P9002'][0])
            service.enqueue('P9002',day_jst(),'daily',rid,'synthetic')
            self.assertEqual(service.run_request(rid)['status'],'done')
            self.assertEqual(len(service.store.convs['P9002']),3);self.assertEqual(service.store.convs['P9002'][0],first)

    def test_actions_report_failure_and_continue_other_selected_users(self):
        service=demo_service()
        with api_identity(admin=True):
            service.repo.set_targets(['P9001','P9002'])
            service.enqueue=Mock(side_effect=[RuntimeError('SECRET'),dict(status='failed',result=dict(error_code='model_rate_limited',failed_slot=2))])
            service.run_request=Mock(return_value=dict(status='failed',result=dict(error_code='model_rate_limited',failed_slot=2)))
            result=run_selected(service,day_jst(),True)
        self.assertEqual(len(result),2);self.assertEqual(result[1]['error_code'],'model_rate_limited')
        self.assertEqual(result[1]['failed_slot'],2);self.assertNotIn('SECRET',json.dumps(result))

    def test_batch_top_level_diagnostics_are_safe_and_nonzero(self):
        stream=io.StringIO()
        with patch('my_avatar.pwa_batch._main',side_effect=ProcessingFailure('batch_disabled')),redirect_stdout(stream):
            self.assertEqual(main(['daily','--apply']),1)
        self.assertEqual(json.loads(stream.getvalue()),dict(status='failed',error_code='batch_disabled'))
