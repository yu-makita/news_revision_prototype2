"""Operator entry point. Read-only by default; never applies DDL."""
import argparse
import json
from datetime import date
from .domain import day_jst, fingerprint


def run(argv=None):
    parser=argparse.ArgumentParser(description='My Avatar operator commands (default: read-only dry-run)')
    parser.add_argument('command',choices=['daily','backfill','corrections','verify'])
    parser.add_argument('--user',action='append',default=[],help='Repeat for selected participant IDs')
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--apply',action='store_true',help='Enable explicitly requested writes/API calls, never DDL')
    mode.add_argument('--dry-run',action='store_true',help='Explicit read-only mode (the default)')
    parser.add_argument('--day',default=day_jst())
    parser.add_argument('--failed-only',action='store_true')
    parser.add_argument('--fetch-news',action='store_true')
    args=parser.parse_args(argv)
    date.fromisoformat(args.day)
    from connection_guard import load_project_environment, validate_project, require_service_enabled, setting
    from runtime_settings import configure_certificate
    load_project_environment()
    configure_certificate()
    validate_project()
    if args.apply:
        if args.command=='backfill':
            if setting('AVATAR_BACKFILL_ENABLED','0')!='1':
                raise ValueError('AVATAR_BACKFILL_ENABLED=1 is required for backfill writes')
        elif args.command=='corrections':
            require_service_enabled('worker')
        elif args.command=='daily':
            require_service_enabled('batch')
    from .store import AvatarStore
    from .engine import AvatarEngine
    store=AvatarStore()
    with store.db.connection() as conn:
        registered={r[0] for r in conn.execute('SELECT user_id FROM app.participants ORDER BY user_id').fetchall()}
    users=args.user or sorted(registered)
    if not set(users)<=registered:
        raise ValueError('Unknown participant ID')
    if args.command=='daily' and args.fetch_news and args.apply:
        from daily_news_batch import run_daily_news_batch
        result=run_daily_news_batch(args.day)
        if result.get('failed_count') or result.get('status')=='error':
            raise RuntimeError('Common news batch failed; per-user generation not started')
    engine=AvatarEngine(store)
    failures=0
    for uid in users:
        token=fingerprint(['operator-report',uid])[:12]
        try:
            if args.failed_only:
                kind={'daily':'daily','backfill':'backfill','corrections':'analysis'}.get(args.command)
                jobs=store.jobs(uid)
                kinds=('analysis','rag') if args.command=='corrections' else (kind,)
                if not any(j['kind'] in kinds and j['status']=='failed' and (args.command!='daily' or j['key']==args.day) for j in jobs):
                    continue
            if args.command=='backfill':
                result=engine.backfill(uid,dry_run=not args.apply)
                failures+=bool(result.get('failed'))
            elif args.command=='daily':
                existing=store.daily(uid,args.day)
                if args.apply:
                    conversation=engine.generate(uid,'daily',day=args.day)
                    result=dict(status='already_saved' if existing else 'saved',conversation_id=conversation['id'])
                else:
                    result=dict(dry_run=True,already_saved=bool(existing))
            elif args.command=='corrections':
                result=engine.process_corrections(uid) if args.apply else dict(dry_run=True,pending=sum(j['status']!='done' and j['kind'] in ('analysis','rag') for j in store.jobs(uid)))
                failures+=bool(result.get('failed'))
            else:
                profiles=store.profiles(uid)
                result=dict(profile_count=len(profiles), evidence_count=len(store.evidence(uid)),
                    conversation_count=len(store.conversations(uid)),correction_count=len(store.corrections(uid)),
                    pending_jobs=sum(j['status']!='done' for j in store.jobs(uid)))
            print(json.dumps(dict(subject=token,**result),ensure_ascii=False))
        except Exception:
            failures+=1
            print(json.dumps(dict(subject=token,status='failed',error_code='operation_failed')))
    return 1 if failures else 0


if __name__=='__main__':
    try:
        raise SystemExit(run())
    except Exception:
        raise SystemExit('My Avatar operation failed. Check protected configuration/schema; no credentials are logged.') from None
