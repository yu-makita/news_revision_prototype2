"""Same-origin API for the React PWA. No Supabase or model credentials reach clients."""
from .public_access_api import Profile as ParticipantProfile
import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID
from fastapi import FastAPI,Request,HTTPException,BackgroundTasks,Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse,FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,ConfigDict,Field
from starlette.concurrency import run_in_threadpool
from access_control import api_identity,api_principal,require_admin
from .domain import day_jst,VALUES

COOKIE='avatar_session'


def private_error(message,status):
    return JSONResponse({'detail':message},status,headers={'Cache-Control':'no-store, private','Vary':'Cookie','X-Content-Type-Options':'nosniff'})


@dataclass(frozen=True)
class ApiSettings:
    origin:str='http://localhost:5173'
    secure:bool=False
    environment:str='local'
    login_mode:str='participant_id'
    demo:bool=False

    def validate(self):
        parsed=urlparse(self.origin)
        if parsed.scheme not in ('http','https') or not parsed.netloc or parsed.path not in ('','/') or parsed.query or parsed.fragment:
            raise ValueError('AVATAR_PUBLIC_ORIGIN must be one origin')
        local=parsed.hostname in ('localhost','127.0.0.1','::1')
        if self.environment!='local' and (not self.secure or parsed.scheme!='https' or self.demo):
            raise ValueError('Production requires HTTPS, secure cookies and real services')
        if (not self.secure or self.demo) and not local:
            raise ValueError('Local/demo configuration requires a localhost origin')
        if self.login_mode not in ('participant_id','code'):raise ValueError('Invalid login mode')

    @classmethod
    def from_environment(cls):
        from connection_guard import load_project_environment,setting
        load_project_environment()
        environment=setting('AVATAR_API_ENV','local')
        return cls(origin=setting('AVATAR_PUBLIC_ORIGIN','http://localhost:5173').rstrip('/'),
            secure=setting('AVATAR_COOKIE_SECURE','0' if environment=='local' else '1')=='1',
            environment=environment,login_mode=setting('AVATAR_LOGIN_MODE','participant_id'),
            demo=setting('AVATAR_API_DEMO','0')=='1')


class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')


class Login(Input):
    user_id:str=Field(min_length=1,max_length=80)
    code:str|None=Field(default=None,max_length=256)


class AdminLogin(Input):
    code:str=Field(min_length=1,max_length=256)


class Correction(Input):
    turn_index:int=Field(ge=0,le=5,strict=True)
    text:str=Field(min_length=1,max_length=4000)
    reason:str=Field(default='',max_length=4000)
    request_id:UUID


class Suggestion(Input):
    turn_index:int=Field(ge=0,le=5,strict=True)


class Targets(Input):
    user_ids:list[str]=Field(max_length=500)
    target_modes:dict[str,str]|None=None


class Generation(Input):
    user_id:str=Field(min_length=1,max_length=80)
    day:date|None=None
    kind:str=Field(default='daily',pattern='^(daily|extra)$')
    request_id:UUID


class Growth(Input):
    value:str
    request_id:UUID
    regenerate:bool=False
    include_detail:bool=False


def csrf(token):
    return hmac.new(token.encode(),b'my-avatar-csrf-v1',hashlib.sha256).hexdigest()


def participant():
    principal=api_principal()
    if not principal or not principal[0]:raise HTTPException(401,'ログインしてください。')
    return principal[0]


def administrator():
    try:require_admin()
    except PermissionError:raise HTTPException(403,'管理者権限が必要です。') from None
    return True


def safely(function,*args):
    try:function(*args)
    except Exception:pass  # Durable jobs/originals remain available for retry; never log payloads.


def create_app(service=None,settings=None):
    settings=settings or ApiSettings.from_environment()
    settings.validate()
    if service is None:
        if settings.demo:
            from .pwa_demo import demo_service
            service=demo_service()
        else:
            from runtime_settings import configure_certificate
            configure_certificate()
            from .pwa_service import PwaService
            service=PwaService()
    app=FastAPI(title='My Avatar API',docs_url=None,redoc_url=None,openapi_url=None)
    app.state.service=service

    @app.middleware('http')
    async def security(request:Request,call_next):
        if not request.url.path.startswith('/api/'):
            response=await call_next(request)
            response.headers['X-Content-Type-Options']='nosniff'
            response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; worker-src 'self'; manifest-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
            if request.url.path in ('/sw.js','/manifest.webmanifest','/'):
                response.headers['Cache-Control']='no-cache'
            return response
        try:
            if request.method not in ('GET','HEAD','OPTIONS'):
                if request.headers.get('origin')!=settings.origin:
                    return private_error('この送信元は許可されていません。',403)
                if int(request.headers.get('content-length','0'))>32768:
                    return private_error('入力が大きすぎます。',413)
            token=request.cookies.get(COOKIE,'')
            session=await run_in_threadpool(service.repo.session,token) if token else None
            request.state.session=session
            request.state.token=token
            if request.method not in ('GET','HEAD','OPTIONS') and request.url.path not in ('/api/login','/api/admin/login','/api/register','/api/recover-id'):
                if not session:return private_error('ログインしてください。',401)
                if not hmac.compare_digest(request.headers.get('x-csrf-token',''),csrf(token)):
                    return private_error('画面を再読み込みして操作してください。',403)
            with api_identity((session or {}).get('user_id'),admin=(session or {}).get('admin',False)):
                response=await call_next(request)
        except Exception:
            response=JSONResponse({'detail':'処理に失敗しました。保存済みのデータは保持されています。'},500)
        response.headers['Cache-Control']='no-store, private'
        response.headers['Vary']='Cookie'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='same-origin'
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request,error):
        return JSONResponse({'detail':'入力内容を確認してください。'},422)

    @app.exception_handler(PermissionError)
    async def forbidden(request,error):
        return JSONResponse({'detail':'このデータにはアクセスできません。'},403)

    @app.exception_handler(ValueError)
    async def missing(request,error):
        return JSONResponse({'detail':'データが見つからないか、入力内容が正しくありません。'},404)

    @app.get('/api/health')
    def health():return {'status':'ok'}

    @app.get('/api/config')
    def config():return dict(login_mode=settings.login_mode,demo=bool(service.demo),schedule_time='05:00',timezone='Asia/Tokyo',daily_count=3,capabilities=['compact_feedback','growth_regenerate','revision_correction_id','growth_detail','onishi_cork'])

    @app.get('/api/session')
    def session(request:Request):
        if not request.state.session:raise HTTPException(401,'ログインしてください。')
        return dict(user_id=request.state.session['user_id'],admin=request.state.session['admin'],csrf=csrf(request.state.token))

    def establish(request,response,uid,admin=False):
        # Revoke an existing browser session when switching accounts/roles.
        if request.state.token:service.repo.logout(request.state.token)
        token=service.repo.create_session(uid,admin)
        response.set_cookie(COOKIE,token,max_age=43200,httponly=True,secure=settings.secure,samesite='strict',path='/api')
        return dict(user_id=uid,admin=admin,csrf=csrf(token))

    @app.post('/api/login')
    def login(body:Login,request:Request,response:JSONResponse):
        uid=body.user_id.strip().upper()
        client=request.client.host if request.client else 'unknown'
        if not service.repo.allow_login('participant:'+client):raise HTTPException(429,'時間をおいて再試行してください。')
        if not re.fullmatch(r'P\d{1,12}',uid) or not service.participant_login(uid,body.code,settings.login_mode):
            raise HTTPException(401,'ログインできませんでした。')
        return establish(request,response,uid)

    @app.post('/api/admin/login')
    def admin_login(body:AdminLogin,request:Request,response:JSONResponse):
        client=request.client.host if request.client else 'unknown'
        if not service.repo.allow_login('admin:'+client):raise HTTPException(429,'時間をおいて再試行してください。')
        if not service.admin_login(body.code):raise HTTPException(401,'ログインできませんでした。')
        return establish(request,response,None,True)

    @app.post('/api/logout')
    def logout(request:Request,response:JSONResponse):
        service.repo.logout(request.state.token)
        response.delete_cookie(COOKIE,path='/api')
        return {'ok':True}

    @app.get('/api/today')
    def today(uid=Depends(participant)):return service.today(uid)

    @app.get('/api/history/calendar')
    def calendar(month:str,uid=Depends(participant)):
        import re
        from datetime import date
        if not re.fullmatch(r'\d{4}-\d{2}',month):raise HTTPException(422,'年月が不正です。')
        try:date.fromisoformat(month+'-01')
        except ValueError:raise HTTPException(422,'年月が不正です。') from None
        if month<'1900-01' or month>'2100-12':raise HTTPException(422,'年月が範囲外です。')
        return service.calendar(uid,month)

    @app.get('/api/profile')
    def profile(uid=Depends(participant)):
        return service.participant_profile(uid)

    @app.put('/api/profile')
    def save_profile(body:ParticipantProfile,uid=Depends(participant)):
        return service.update_participant_profile(uid,body.model_dump())

    @app.get('/api/history')
    def history(limit:int=60,uid=Depends(participant)):
        if not 1<=limit<=500:raise HTTPException(422,'件数が不正です。')
        return service.history(uid,limit)

    @app.get('/api/conversations/{cid}')
    def detail(cid:UUID,version_id:UUID|None=None,uid=Depends(participant)):return service.detail(uid,str(cid),str(version_id) if version_id else None)

    @app.get('/api/values')
    def values(uid=Depends(participant)):return service.values(uid)

    @app.post('/api/conversations/{cid}/corrections',status_code=201)
    def correct(cid:UUID,body:Correction,tasks:BackgroundTasks,uid=Depends(participant)):
        rid=service.correct(uid,str(cid),body.turn_index,body.text,body.reason,str(body.request_id))
        tasks.add_task(safely,service.process,uid)
        return {'id':rid,'status':'saved'}

    @app.post('/api/conversations/{cid}/suggestions')
    def suggestions(cid:UUID,body:Suggestion,uid=Depends(participant)):
        return {'suggestions':service.suggestions(uid,str(cid),body.turn_index)}

    @app.post('/api/corrections/retry',status_code=202)
    def retry(tasks:BackgroundTasks,uid=Depends(participant)):
        tasks.add_task(safely,service.process,uid)
        return {'status':'queued'}

    @app.post('/api/growth')
    def growth(body:Growth,uid=Depends(participant)):
        if body.value not in VALUES:raise HTTPException(422,'価値観が不正です。')
        def before_generate():
            if not service.repo.allow_login('growth:'+uid):raise HTTPException(429,'時間をおいて再試行してください。')
        return service.growth(uid,body.value,str(body.request_id),regenerate=body.regenerate,before_generate=before_generate,include_detail=body.include_detail)

    @app.get('/api/admin/users',dependencies=[Depends(administrator)])
    def users():return {'users':service.repo.roster(),'schedule_time':'05:00','timezone':'Asia/Tokyo','count':3}

    @app.put('/api/admin/targets',dependencies=[Depends(administrator)])
    def targets(body:Targets):
        ids=sorted(set(body.user_ids))
        if any(not re.fullmatch(r'P\d{1,12}',uid) for uid in ids):raise HTTPException(422,'参加者IDが不正です。')
        service.repo.set_targets(ids,body.target_modes)
        return {'user_ids':service.repo.targets()}

    @app.post('/api/admin/generations',status_code=202,dependencies=[Depends(administrator)])
    def generate(body:Generation,request:Request,tasks:BackgroundTasks):
        job=service.enqueue(body.user_id,body.day.isoformat() if body.day else day_jst(),body.kind,str(body.request_id),hashlib.sha256(request.state.token.encode()).hexdigest())
        if job['status']!='done':tasks.add_task(safely,service.run_request,job['id'])
        return job

    @app.get('/api/admin/generations/{rid}',dependencies=[Depends(administrator)])
    def generation(rid:UUID):return service.repo.request(str(rid))

    from .workspace_api import register as register_workspace
    register_workspace(app,service,participant,safely)
    from .public_access_api import register as register_public_access
    register_public_access(app,service,settings)
    from .onishi_api import register as register_onishi
    register_onishi(app,service,participant,administrator)
    from .integrated_api import register
    register(app,service,participant,administrator)
    dist=Path(__file__).resolve().parents[1]/'frontend/dist'
    if dist.is_dir():
        # Vite build contains public assets only; .env and Python files are never mounted.
        app.mount('/',StaticFiles(directory=dist,html=True),name='pwa')
    return app
