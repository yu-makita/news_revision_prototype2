"""Public origin-checked endpoints, without profile listing or automatic login."""
from typing import Literal
from uuid import UUID
from fastapi import Request,HTTPException
from pydantic import BaseModel,ConfigDict,Field,field_validator
from .public_access import OPTIONS,options,anonymous,RegistrationConflict

class Input(BaseModel):model_config=ConfigDict(extra='forbid')
class BigFive(Input):
    extraversion:int|None=Field(default=50,ge=0,le=100,strict=True)
    agreeableness:int|None=Field(default=50,ge=0,le=100,strict=True)
    conscientiousness:int|None=Field(default=50,ge=0,le=100,strict=True)
    emotionality:int|None=Field(default=50,ge=0,le=100,strict=True)
    creativity:int|None=Field(default=50,ge=0,le=100,strict=True)
class Profile(Input):
    display_name:str=Field(min_length=1,max_length=80)
    age:int|None=Field(default=None,ge=0,le=130,strict=True)
    affiliation:str=Field(default='',max_length=160)
    position:str=Field(default='',max_length=80)
    gender:Literal['未選択','男性','女性','その他']='未選択'
    occupation:str|None=Field(default='未選択',max_length=160)
    prefecture:str='未選択'
    interests:list[str]=Field(default_factory=list,max_length=10)
    big5:BigFive=Field(default_factory=BigFive)
    speech_style_id:Literal['neutral','polite','frank','crude','dialect','feminine']='neutral'
    @field_validator('display_name','affiliation','position')
    @classmethod
    def trim(cls,v):
        return v.strip()
    @field_validator('display_name')
    @classmethod
    def required_name(cls,v):
        if not v:raise ValueError('氏名・表示名を入力してください。')
        return v
    @field_validator('prefecture')
    @classmethod
    def valid_prefecture(cls,v):
        if v not in OPTIONS['prefectures']:raise ValueError('invalid prefecture')
        return v
    @field_validator('interests')
    @classmethod
    def valid_interests(cls,v):
        if len(set(v))!=len(v) or any(i not in OPTIONS['interests'] for i in v):raise ValueError('invalid interests')
        return v
class Registration(Input):
    profile:Profile
    request_id:UUID
    access_code:str|None=Field(default=None,min_length=12,max_length=256)
class Recovery(Input):
    display_name:str=Field(min_length=1,max_length=80)
    age:int=Field(ge=0,le=130,strict=True)

def register(app,service,settings):
    def limit(request,key):
        anonymous()
        if request.state.session:raise HTTPException(409,'ログアウトしてから利用してください。')
        if not service.repo.allow_login(key+':'+(request.client.host if request.client else 'unknown')):raise HTTPException(429,'時間をおいて再試行してください。')
    @app.exception_handler(RegistrationConflict)
    async def conflict(request,error):
        from .api import private_error
        return private_error(str(error),409)
    @app.get('/api/registration-options')
    def registration_options():return options()
    @app.post('/api/register')
    def register_participant(body:Registration,request:Request):
        limit(request,'register')
        if settings.login_mode=='code' and not body.access_code:raise HTTPException(422,'ログインコードを入力してください。')
        if settings.login_mode!='code' and body.access_code is not None:raise HTTPException(422,'このログイン方式ではコードを登録しません。')
        uid=service.register_participant(body.profile.model_dump(),str(body.request_id),body.access_code)
        return dict(user_id=uid,registered=True)
    @app.post('/api/recover-id')
    def recover_id(body:Recovery,request:Request):
        limit(request,'recover')
        result=service.recover_participant(body.display_name,body.age)
        if result.status=='unavailable':raise HTTPException(503,'現在、参加者IDの確認を利用できません。研究管理者へお問い合わせください。')
        if result.status!='matched':return dict(status='not_found',message='入力された情報に一致する登録情報を確認できませんでした。入力内容をご確認ください。')
        return dict(status='matched',user_id=result.user_id)
