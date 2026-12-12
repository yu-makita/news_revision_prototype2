"""05:00 JST batch: only administrator-selected users; three immutable daily slots."""
import argparse
import json
import uuid
from datetime import date
from .domain import day_jst,fingerprint
from access_control import admin_subject


def run_selected(service,day,apply=False):
    from access_control import require_admin
    require_admin()
    results=[]
    # Re-read selection before each user to honor administrator changes during a run.
    for uid in service.repo.targets():
        if uid not in service.repo.targets():continue
        if not apply:
            with admin_subject(uid):
                results.append(dict(subject=fingerprint(uid)[:12],missing=3-len(service.repo.slots(uid,day))))
            continue
        rid=str(uuid.uuid5(uuid.NAMESPACE_URL,f'my-avatar-pwa:daily:{uid}:{day}'))
        try:
            job=service.enqueue(uid,day,'daily',rid,'scheduled')
            if job['status']!='done':job=service.run_request(rid)
            results.append(dict(subject=fingerprint(uid)[:12],status=job['status'] if job else 'busy'))
        except Exception:
            results.append(dict(subject=fingerprint(uid)[:12],status='failed'))
    return results


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['daily','worker'])
    parser.add_argument('--day',default=day_jst())
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--fetch-news',action='store_true')
    parser.add_argument('--max-jobs',type=int,default=20)
    args=parser.parse_args(argv);date.fromisoformat(args.day)
    from connection_guard import load_project_environment,require_service_enabled
    from runtime_settings import configure_certificate
    load_project_environment();configure_certificate()
    if args.apply:require_service_enabled('batch')
    from .pwa_service import PwaService
    service=PwaService()
    if args.command=='daily':
        # Empty selection never triggers news/API calls.
        if service.repo.targets() and args.apply and args.fetch_news:
            from daily_news_batch import run_daily_news_batch
            result=run_daily_news_batch(args.day)
            if result.get('failed_count'):raise RuntimeError('共通ニュースの取得に失敗しました。')
        result=run_selected(service,args.day,args.apply)
    else:
        if not args.apply:result={'dry_run':True}
        else:
            if not 1<=args.max_jobs<=100:raise ValueError('ジョブ数は1〜100です。')
            result=[]
            for _ in range(args.max_jobs):
                job=service.run_request()
                if job is None:break
                result.append({'status':job['status']})
            # Durable confirmed feedback can resume after a web process restart.
            from access_control import api_identity
            with api_identity(admin=True):
                for participant in service.repo.roster():
                    uid=participant['user_id']
                    with admin_subject(uid):
                        from .workspace import workspace
                        report=workspace(service).process(uid)
                        if report['done'] or report['failed']:result.append({'status':'failed' if report['failed'] else 'done','learning':report})
    print(json.dumps(result,ensure_ascii=False))
    return 1 if isinstance(result,list) and any(r.get('status') in ('failed','busy') for r in result) else 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception:raise SystemExit('PWA batch failed. Check protected server configuration; no credentials are logged.') from None
