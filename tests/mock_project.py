"""Opt-in synthetic project settings for tests, never an application configuration.

Keep real startup/service guards enabled. Supply their explicit prerequisites and
fail if an unexpected database connection escapes a test's own storage mock.
"""
import os
from contextlib import contextmanager
from pathlib import Path
import tempfile
from unittest.mock import patch
import certifi
import connection_guard

@contextmanager
def configured_project(**overrides):
    system={key:value for key,value in os.environ.items() if key in {
        'SYSTEMROOT','WINDIR','PATH','TEMP','TMP','USERPROFILE','APPDATA','LOCALAPPDATA',
        'PROGRAMDATA','COMSPEC','PATHEXT','HOMEDRIVE','HOMEPATH','NUMBER_OF_PROCESSORS',
        'HOME','LANG','LC_ALL','VIRTUAL_ENV'}}
    values=dict(system,PGHOST='postgres.fixture.invalid',PGPORT='5432',PGDATABASE='synthetic',
        PGUSER='synthetic',PGPASSWORD='synthetic-not-a-real-password',PGSSLROOTCERT=certifi.where(),
        PGSSLMODE='verify-full',APP_ENV='local',RAG_BACKEND='pgvector',
        DAILY_NEWS_BATCH_ENABLED='0',CORRECTION_WORKER_ENABLED='0',PERFORMANCE_LOG_ENABLED='0')
    values.update(overrides)
    with tempfile.TemporaryDirectory() as directory,patch.object(connection_guard,'ROOT',Path(directory)), \
            patch.dict(os.environ,values,clear=True),patch('streamlit.secrets',{}), \
            patch('psycopg.connect',side_effect=AssertionError('Unexpected external database connection in a mock test')), \
            patch('postgres_pool.application_connection',side_effect=AssertionError('Unexpected database pool acquisition in a mock test')):
        yield values
