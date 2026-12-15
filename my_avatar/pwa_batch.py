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
            row=dict(subject=fingerprint(uid)[:12],status=job['status'] if job else 'busy')
            if job and job['status']=='failed':
                from failure_diagnostics import CODES
                detail=job.get('result') or {}
                row['error_code']=detail.get('error_code') if detail.get('error_code') in CODES else 'generation_failed'
                if detail.get('failed_slot') in (1,2,3):row['failed_slot']=detail['failed_slot']
            results.append(row)
        except Exception as exc:
            from failure_diagnostics import failure_code,log_failure
            code=failure_code(exc);log_failure(code,stage='batch')
            results.append(dict(subject=fingerprint(uid)[:12],status='failed',error_code=code))
    return results


def _main(argv=None):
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
            if result.get('failed_count') or result.get('status')=='error':
                from failure_diagnostics import ProcessingFailure
                raise ProcessingFailure('news_fetch_failed')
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


def main(argv=None):
    try:return _main(argv)
    except Exception as exc:
        from failure_diagnostics import failure_code,log_failure
        code=failure_code(exc);log_failure(code,stage='batch')
        print(json.dumps(dict(status='failed',error_code=code)))
        return 1


if __name__=='__main__':
    raise SystemExit(main())
