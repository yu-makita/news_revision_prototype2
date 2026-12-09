"""Run mock tests without importing a user's .env, Secrets or API keys.

Usage: python tests/run_isolated.py [-p 'test_my_avatar*.py'] [-v]
Individual tests may install their own temporary guard configuration as usual.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-p','--pattern',default='test*.py')
    parser.add_argument('-v','--verbose',action='store_true')
    args=parser.parse_args()
    import connection_guard
    allowed={'SYSTEMROOT','WINDIR','PATH','TEMP','TMP','USERPROFILE','APPDATA','LOCALAPPDATA',
             'PROGRAMDATA','COMSPEC','PATHEXT','HOMEDRIVE','HOMEPATH','NUMBER_OF_PROCESSORS',
             'HOME','LANG','LC_ALL','VIRTUAL_ENV'}
    environment={k:v for k,v in os.environ.items() if k in allowed}
    environment['PERFORMANCE_LOG_ENABLED']='0'
    directory=ROOT/'.local_transfer'
    directory.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory,prefix='isolated-tests-') as temporary, \
         patch.object(connection_guard,'ROOT',Path(temporary)),patch.dict(os.environ,environment,clear=True), \
         patch('streamlit.secrets',{}):
        suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'),pattern=args.pattern)
        result=unittest.TextTestRunner(verbosity=2 if args.verbose else 1).run(suite)
    print(json.dumps(dict(tests=result.testsRun,failures=[str(t) for t,_ in result.failures],
                          errors=[str(t) for t,_ in result.errors]),ensure_ascii=False))
    return 0 if result.wasSuccessful() else 1


if __name__=='__main__':
    raise SystemExit(main())
