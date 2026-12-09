"""Ordinary PG-only configuration across app, CLI and guarded connect (no real DB)."""
import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
import connection_guard as guard


class SimplifiedConnectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path(guard.__file__).parent,prefix='.connection-test-')
        self.addCleanup(self.temp.cleanup)
        self.values=dict(PGHOST='db.example.invalid',PGPORT='55432',PGDATABASE='avatar',PGUSER='avatar',
                         PGPASSWORD='synthetic-only',PGSSLROOTCERT='synthetic-ca.crt',PGSSLMODE='verify-full')
        for context in (patch.object(guard,'ROOT',Path(self.temp.name)),patch.dict(os.environ,self.values,clear=True)):
            context.start();self.addCleanup(context.stop)

    def test_direct_connect_never_queries_identity_table(self):
        from migration_tools.postgres import connect
        conn=Mock();conn.pgconn.ssl_in_use=True;conn.info=SimpleNamespace(transaction_status=0)
        with patch('psycopg.connect',return_value=conn) as raw:
            self.assertIs(connect(guard.connection_settings()),conn)
        self.assertEqual(raw.call_args.kwargs['sslmode'],'verify-full')
        self.assertEqual(raw.call_args.kwargs['sslrootcert'],'synthetic-ca.crt')
        conn.execute.assert_not_called()

    def test_cli_backfill_daily_corrections_and_verify_without_project_keys(self):
        from my_avatar.cli import run
        store=MagicMock();store.db.connection.return_value.__enter__.return_value.execute.return_value.fetchall.return_value=[('P1',)]
        store.daily.return_value=None;store.jobs.return_value=[];store.profiles.return_value=[]
        store.evidence.return_value=[];store.conversations.return_value=[];store.corrections.return_value=[]
        engine=Mock();engine.backfill.return_value={'failed':0};engine.generate.return_value={'id':'synthetic'}
        engine.process_corrections.return_value={'failed':0}
        extra=dict(AVATAR_BACKFILL_ENABLED='1',DAILY_NEWS_BATCH_ENABLED='1',CORRECTION_WORKER_ENABLED='1')
        with patch.dict(os.environ,extra),patch('my_avatar.store.AvatarStore',return_value=store), \
             patch('my_avatar.engine.AvatarEngine',return_value=engine),patch('sys.stdout',new_callable=io.StringIO):
            for args in (['backfill','--dry-run'],['backfill','--apply'],['daily','--dry-run'],['daily','--apply'],
                         ['corrections','--dry-run'],['corrections','--apply'],['verify']):
                self.assertEqual(run(args),0)
        engine.backfill.assert_any_call('P1',dry_run=True)
        engine.backfill.assert_any_call('P1',dry_run=False)
        engine.generate.assert_called_once()
        engine.process_corrections.assert_called_once_with('P1')

    def test_app_authenticated_home_with_pg_only_configuration(self):
        from streamlit.testing.v1 import AppTest
        store=Mock();store.daily.return_value=None
        engine=Mock(store=store)
        # Avoid the first-access LLM fallback; this test verifies boot/routing only.
        with patch('runtime_settings.bootstrap_streamlit'),patch('participant_auth.render_admin_access'), \
             patch('my_avatar.ui.render') as render:
            app=AppTest.from_file(str(Path(guard.__file__).parent/'app.py'),default_timeout=20)
            app.session_state['user_id']='P1';app.session_state['_authenticated_user_id']='P1'
            app.run()
        self.assertFalse(app.exception);self.assertFalse(app.error)
        render.assert_called_once_with('P1')

    def test_stale_project_values_do_not_conflict_with_local_configuration(self):
        (guard.ROOT/'.env').write_text('PROJECT_NAME=obsolete-local\nPROJECT_ENVIRONMENT_ID=old-local\n',encoding='utf-8')
        with patch.dict(os.environ,dict(PROJECT_NAME='obsolete-environment',PROJECT_ENVIRONMENT_ID='old-environment')):
            self.assertEqual(guard.connection_settings()['dbname'],'avatar')

    def test_sql014_has_no_identity_table_dependency(self):
        sql=(Path(guard.__file__).parent/'migration_tools/014_my_avatar.sql').read_text(encoding='utf-8')
        self.assertNotIn('prototype2_guard',sql)
        self.assertNotIn('environment_identity',sql)


if __name__=='__main__':unittest.main()
