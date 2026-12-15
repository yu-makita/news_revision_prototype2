import copy
import unittest
from my_avatar.learning_results import batch_result


def profile(score=65,learning=32,version='evidence-coverage-2'):
    return dict(score=score,learning=learning,learning_version=version)


class LearningResultTests(unittest.TestCase):
    def event(self,source='a',kind='correction',status='done',**kw):
        return dict(source_id=source,kind=kind,batch_id='batch',confirmed_at='saved',analysis_status=status,rag_status='done',**kw)
    def result(self,rows,events=None):
        return batch_result(dict(latest_batch='batch',feedback=events or [self.event()]),rows)
    def row(self,before,after,value='権力',source='a'):
        return dict(source_id=source,value=value,before=before,after=after)
    def test_score_up_down_unchanged_and_learning_points_are_independent(self):
        r=self.result([self.row(profile(),profile(59,38)),self.row(profile(74,46),profile(79,51),'自主性'),self.row(profile(81,62),profile(81,62),'安全')])
        rows={v['value']:v for v in r['values']}
        self.assertEqual((rows['権力']['score_delta'],rows['権力']['learning_delta']),(-6,6))
        self.assertEqual((rows['自主性']['score_delta'],rows['自主性']['learning_delta']),(5,5))
        self.assertFalse(rows['安全']['changed']);self.assertEqual(rows['安全']['learning_delta'],0)
    def test_tied_timestamps_and_multiple_events_use_causal_saved_pairs(self):
        a,b,c=profile(),profile(59,38),profile(61,40)
        rows=[self.row(b,c,source='b'),self.row(a,b),self.row(b,b,source='c')]
        r=self.result(rows,[self.event(),self.event('b','affirmation'),self.event('c')])
        v=r['values'][0];self.assertEqual(v['before'],a);self.assertEqual(v['after'],c)
        self.assertEqual((v['score_delta'],v['learning_delta']),(-4,8));self.assertEqual(r['counts']['affirmations'],1)
    def test_interleaved_other_update_is_never_presented_as_our_delta(self):
        r=self.result([self.row(profile(),profile(59,38)),self.row(profile(60,39),profile(61,40),source='b')],[self.event(),self.event('b')])
        v=r['values'][0];self.assertFalse(v['complete_chain']);self.assertIsNone(v['score_delta']);self.assertIsNone(v['before']);self.assertEqual(len(v['event_updates']),2)
    def test_missing_before_never_defaults_to_zero(self):
        v=self.result([self.row(None,profile())])['values'][0]
        self.assertIsNone(v['before']);self.assertEqual(v['after'],profile());self.assertIsNone(v['score_delta']);self.assertIsNone(v['learning_delta'])
    def test_formula_change_does_not_report_false_learning_decline(self):
        v=self.result([self.row(profile(81.72,26.78,'legacy-1'),profile(76.38,22.65))])['values'][0]
        self.assertEqual(v['score_delta'],-5.34);self.assertIsNone(v['learning_delta']);self.assertFalse(v['learning_comparable'])
    def test_failure_and_rag_success_are_not_score_update_success(self):
        r=self.result([],[self.event(status='failed',analysis=dict(judgment_criteria=['失敗した未確定分析']))])
        self.assertEqual(r['analysis_state'],'failed');self.assertEqual(r['rag_state'],'completed');self.assertEqual(r['update_state'],'not_recorded');self.assertEqual(r['values'],[]);self.assertEqual(r['learned_points'],[])
    def test_processing_keeps_saved_partial_result_and_counts(self):
        r=self.result([self.row(profile(),profile(59,38))],[self.event(),self.event('b',status='running')])
        self.assertEqual(r['analysis_state'],'processing');self.assertEqual(r['counts']['analysis_completed'],1);self.assertEqual(r['compared_events'],1)
    def test_unrelated_batch_source_and_unconfirmed_drafts_are_excluded(self):
        draft=self.event('draft');draft['confirmed_at']=None
        other=self.event('other');other['batch_id']='older'
        r=self.result([self.row(profile(),profile(1,99),source='other')],[self.event(),draft,other])
        self.assertEqual(r['counts']['total'],1);self.assertEqual(r['values'],[])
    def test_criteria_are_verbatim_persisted_analysis_with_no_generated_text(self):
        events=[self.event(analysis=dict(judgment_criteria=['二人で運ぶ作業は先にペアを決めたい。'])),self.event('b','affirmation',analysis=dict(summary='本人がこの返答を承認した。'))]
        r=self.result([],events);self.assertEqual(r['learned_points'],['二人で運ぶ作業は先にペアを決めたい。','本人がこの返答を承認した。'])
    def test_reload_is_read_only_and_no_latest_batch_has_no_result(self):
        data=dict(latest_batch='batch',feedback=[self.event()]);rows=[self.row(profile(),profile(59,38))];original=copy.deepcopy((data,rows))
        self.assertEqual(batch_result(data,rows),batch_result(copy.deepcopy(data),copy.deepcopy(rows)));self.assertEqual((data,rows),original)
        self.assertIsNone(batch_result(dict(feedback=[]),[]))
