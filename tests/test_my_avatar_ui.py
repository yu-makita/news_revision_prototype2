"""Streamlit state and read-only rendering contracts with synthetic saved data."""
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from streamlit.testing.v1 import AppTest
from my_avatar.domain import VALUES, calculate, day_jst
from my_avatar.ui import render


def fixture():
    conv=dict(id='00000000-0000-4000-8000-000000000001',conversation_title='休日の過ごし方',
        topic_summary='日常の選択',conversation_mode='daily',target_value_type=None,topic_source_ids=[],
        opponent_profile=dict(name='架空の案内人AI',role='暮らしを考えるAI',stance='新しい経験も大切'),
        messages=[dict(turn_index=i,speaker='opponent' if i%2==0 else 'avatar',text='保存済みの発言'+str(i),referenced_memory_ids=[]) for i in range(6)],
        created_at='2026-12-09T06:00:00+09:00',daily_date=day_jst())
    engine=Mock()
    engine.store.daily.return_value=conv
    engine.store.conversation.return_value=conv
    engine.store.conversations.return_value=[conv]
    engine.store.profiles.return_value=[calculate([],v) for v in VALUES]
    engine.store.corrections.return_value=[]
    engine.store.jobs.return_value=[]
    engine.growth_plan.return_value=dict(value='自主性',title='日常の選択',understood='まだ根拠が少ない',unknowns=['条件と優先順位'])
    return engine,conv


class AvatarUITests(unittest.TestCase):
    def app(self,engine,page='ホーム'):
        with patch('my_avatar.ui.AvatarEngine',return_value=engine):
            app=AppTest.from_string('''
import streamlit as st
from my_avatar.ui import render
render('P1')
''',default_timeout=20)
            app.session_state['avatar_page']=page
            app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        return app
    def test_home_saved_dialogue_calls_no_generation(self):
        e,c=fixture();app=self.app(e)
        self.assertIn('今日のあなたの分身は？',[t.value for t in app.title]);e.generate.assert_not_called()
    def test_only_three_avatar_correction_buttons(self):
        e,c=fixture()
        with patch('my_avatar.ui.AvatarEngine',return_value=e):
            app=AppTest.from_string("import streamlit as st\nfrom my_avatar.ui import render\nrender('P1')",default_timeout=20)
            app.session_state['avatar_page']='対話';app.session_state['avatar_conversation']=c['id'];app.run()
        self.assertFalse(app.exception);self.assertFalse(app.error)
        self.assertEqual(sum(b.label=='発言を訂正' for b in app.button),3)
    def test_values_use_saved_actual_scores(self):
        e,c=fixture();profiles=e.store.profiles.return_value;profiles[0]['score']=73.25;profiles[0]['learning']=12.5
        app=self.app(e,'価値観')
        self.assertEqual(app.metric[0].value,'73.25/100');self.assertEqual(app.metric[1].value,'12.5%')
        e.generate.assert_not_called()
    def test_history_has_saved_title(self):
        e,c=fixture();app=self.app(e,'履歴')
        self.assertIn(c['conversation_title'],[x.value for x in app.subheader]);e.generate.assert_not_called()
    def test_navigation_preserves_draft(self):
        e,c=fixture()
        with patch('my_avatar.ui.AvatarEngine',return_value=e):
            app=AppTest.from_string("import streamlit as st\nfrom my_avatar.ui import render\nrender('P1')",default_timeout=20)
            app.session_state['avatar_draft_keep_text']='編集中の本人原文'
            app.run();app.button(key='avatar_nav_価値観').click().run()
            self.assertEqual(app.session_state['avatar_draft_keep_text'],'編集中の本人原文')
            self.assertFalse(app.error);self.assertFalse(app.exception)
    def test_missing_daily_fallback_only_once_on_failure(self):
        e,c=fixture();e.store.daily.return_value=None;e.generate.side_effect=RuntimeError('offline')
        with patch('my_avatar.ui.AvatarEngine',return_value=e):
            app=AppTest.from_string("from my_avatar.ui import render\nrender('P1')",default_timeout=20).run()
            app.run()
        self.assertEqual(e.generate.call_count,1)
    def test_authenticated_main_app_uses_avatar_and_logout_clears_drafts(self):
        e,c=fixture()
        with patch('runtime_settings.bootstrap_streamlit'),patch('runtime_settings.validate_public_configuration'), \
             patch('connection_guard.validate_project'),patch('my_avatar.ui.AvatarEngine',return_value=e), \
             patch('participant_auth.render_admin_access'):
            app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'app.py'),default_timeout=20)
            for key,value in dict(user_id='P1',_authenticated_user_id='P1',avatar_draft_secret_text='本人の下書き').items():
                app.session_state[key]=value
            app.run()
            self.assertFalse(app.exception);self.assertFalse(app.error)
            self.assertIn('今日のあなたの分身は？',[t.value for t in app.title])
            self.assertNotIn('利用するモードを選択してください',[s.value for s in app.subheader])
            e.generate.assert_not_called()
            app.button(key='avatar_logout').click().run()
            self.assertNotIn('avatar_draft_secret_text',app.session_state)
            self.assertIsNone(app.session_state['user_id'])


if __name__=='__main__':unittest.main()
