"""Persisted learning presentation; no DB, model, or write calls."""
import unittest
from unittest.mock import Mock
from contextlib import nullcontext
from access_control import api_identity
from my_avatar.news_learning import result


class NewsLearningTests(unittest.TestCase):
    def database(self, states=(), sync='pending', evidence=True):
        db=Mock()
        db.records.side_effect=lambda name,uid: [dict(correction_id='c',revision_id='r',pinecone_sync_status=sync)] if evidence and name=='correction_evidence' else []
        db.current_values.return_value=[dict(correction_id='c',correction_revision_id='r',confirmation_status='confirmed_user_text',value_text='通院時には時間を重視する。',user_rating='一部合っている'),dict(correction_id='other',correction_revision_id='r',confirmation_status='confirmed',value_text='他の回答')]
        db.connection.return_value=nullcontext(db)
        db.execute.side_effect=[Mock(fetchall=Mock(return_value=states)),Mock(fetchall=Mock(return_value=[]))]
        return db
    def test_pending_completed_failed_and_retry_are_distinct(self):
        for states,expected in [([('rag_sync','pending'),('common_extract','pending')],'pending'),([('rag_sync','succeeded'),('common_extract','running')],'pending'),([('rag_sync','succeeded'),('common_extract','succeeded')],'completed'),([('rag_sync','dead')],'failed'),([('rag_sync','retry')],'failed')]:
            with self.subTest(states=states),api_identity('P9001'):
                db=self.database(states);r=result(db,'P9001','c')
                self.assertEqual(r['status'],expected);self.assertEqual(r['score_changes'],[])
                self.assertEqual(r['individual_values'][0]['text'],'通院時には時間を重視する。')
                self.assertEqual(db.execute.call_args_list[0].args[1],('P9001','c','r'))
    def test_unchanged_scores_are_not_invented_and_unconfirmed_values_hidden(self):
        db=self.database(sync='synced');db.current_values.return_value=[dict(correction_id='c',correction_revision_id='old',confirmation_status='confirmed',value_text='旧版'),dict(correction_id='c',correction_revision_id='r',confirmation_status='uncertain',value_text='未確認')]
        with api_identity('P9001'):r=result(db,'P9001','c')
        self.assertEqual(r['status'],'completed');self.assertEqual(r['individual_values'],[]);self.assertEqual(r['score_changes'],[])
    def test_missing_legacy_result_is_unknown_not_completed(self):
        db=self.database(evidence=False)
        with api_identity('P9001'):r=result(db,'P9001','c')
        self.assertEqual(r['status'],'unknown');db.connection.assert_not_called()
    def test_foreign_owner_is_rejected_before_read(self):
        db=self.database()
        with api_identity('P9002'),self.assertRaises(PermissionError):result(db,'P9001','c')
        db.records.assert_not_called()

    def test_score_differences_use_only_persisted_pairs(self):
        from my_avatar.news_learning import score_changes
        self.assertEqual(score_changes([('自主性',{'score':62},{'score':65}),('安全',{'score':74},{'score':72}),('同調',{'score':50},{'score':50}),('権力',None,{'score':60}),('快楽',{'score':float('nan')},{'score':60})]),[dict(value='自主性',before=62,after=65,delta=3),dict(value='安全',before=74,after=72,delta=-2)])

    def test_old_synced_original_does_not_mark_current_revision_complete(self):
        db=self.database(sync='synced')
        root=dict(correction_id='c',revision_id='r',pinecone_sync_status='synced')
        revision=dict(correction_id='c',revision_id='r2',parent_revision_id='r',revision_number=1,final_type='unknown',user_corrected_text='新しい本人原文',input_kind='replacement',user_final_opinion='新しい本人原文',user_reason='',updated_at='',created_at='',confirmed_value=False,pinecone_sync_status='pending')
        db.records.side_effect=lambda name,uid:[root] if name=='correction_evidence' else [revision]
        with api_identity('P9001'):r=result(db,'P9001','c')
        self.assertEqual(r['status'],'pending');self.assertEqual(r['rag_status'],'pending')
        self.assertEqual(db.execute.call_args_list[0].args[1],('P9001','c','r2'))
