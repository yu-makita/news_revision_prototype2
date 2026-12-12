"""Integrated news and read-only administrator routes. All roles are server checked."""
from datetime import date
from typing import Literal
from uuid import UUID
from fastapi import Depends,Query,HTTPException
from fastapi.responses import Response
from pydantic import BaseModel,ConfigDict,Field
from access_control import require_owner
from research_data import clean,csv_bytes,display_rows

class Body(BaseModel):model_config=ConfigDict(extra='forbid')
class Start(Body):request_id:UUID
class Select(Body):news_id:str=Field(min_length=1,max_length=200)
class Review(Body):
    selected_id:str=Field(min_length=1,max_length=20)
    text:str=Field(default='',max_length=4000)
class Rating(Body):
    rating:Literal['合っている','一部合っている','違う','判断できない']
    correction:str=Field(default='',max_length=4000)
class Save(Body):
    final_opinion:str=Field(min_length=1,max_length=8000)
    reason:str=Field(default='',max_length=4000)
    category:str|None=Field(default=None,max_length=80)
    ratings:list[Rating]=Field(max_length=30)
    user_added:str=Field(default='',max_length=4000)


def register(app,service,participant,administrator):
    def news():
        if not hasattr(service,'news'):
            from .news_service import NewsService
            service.news=NewsService(service.repo.db)
        return service.news
    def console():
        if not hasattr(service,'console'):
            from .admin_service import AdminService
            service.console=AdminService(service.repo.db)
        return service.console
    @app.get('/api/news/history')
    def history(uid=Depends(participant)):
        require_owner(uid);return clean(news().history(uid))
    @app.post('/api/news/recommend')
    def recommend(body:Start,uid=Depends(participant)):
        if not service.repo.allow_login('news:'+uid):raise HTTPException(429,'時間をおいて再試行してください。')
        return clean(news().recommend(uid,str(body.request_id)))
    @app.get('/api/news/flows/{fid}')
    def flow(fid:UUID,uid=Depends(participant)):return clean(news().get(uid,str(fid)))
    @app.post('/api/news/flows/{fid}/select')
    def select(fid:UUID,body:Select,uid=Depends(participant)):return clean(news().select(uid,str(fid),body.news_id))
    @app.post('/api/news/flows/{fid}/predict')
    def predict(fid:UUID,uid=Depends(participant)):return clean(news().predict(uid,str(fid)))
    @app.post('/api/news/flows/{fid}/review')
    def review(fid:UUID,body:Review,uid=Depends(participant)):return clean(news().review(uid,str(fid),body.selected_id,body.text))
    @app.post('/api/news/flows/{fid}/save')
    def save(fid:UUID,body:Save,uid=Depends(participant)):
        return clean(news().save(uid,str(fid),body.final_opinion,body.reason,body.category,[r.model_dump() for r in body.ratings],body.user_added))
    @app.get('/api/news/flows/{fid}/learning')
    def learning(fid:UUID,uid=Depends(participant)):return clean(news().learning(uid,str(fid)))
    @app.post('/api/news/flows/{fid}/learning/retry')
    def retry_learning(fid:UUID,uid=Depends(participant)):return clean(news().retry_learning(uid,str(fid)))
    admin=[Depends(administrator)]
    @app.get('/api/admin/generations',dependencies=admin)
    def generation_jobs():return clean(service.repo.recent_requests())
    @app.get('/api/admin/console/users',dependencies=admin)
    def users(search:str=Query(default='',max_length=200),page:int=Query(default=1,ge=1,le=10000)):return console().directory(search,page)
    @app.get('/api/admin/console/users/{uid}',dependencies=admin)
    def profile(uid:str):return console().profile(uid)
    @app.get('/api/admin/console/users/{uid}/usage',dependencies=admin)
    def usage(uid:str,zone:Literal['UTC','Asia/Tokyo']='Asia/Tokyo'):return console().usage(uid,'Asia/Tokyo')
    @app.get('/api/admin/console/dashboard',dependencies=admin)
    def dashboard(zone:Literal['UTC','Asia/Tokyo']='Asia/Tokyo'):return console().dashboard('Asia/Tokyo')
    @app.get('/api/admin/console/jobs',dependencies=admin)
    def jobs():return console().jobs()
    @app.get('/api/admin/console/catalog',dependencies=admin)
    def catalog():return console().catalog()
    def filters(user_id:str|None=None,start:date|None=None,end:date|None=None,keyword:str=Query(default='',max_length=200),page:int=Query(default=1,ge=1,le=10000),size:int=Query(default=25,ge=1,le=100),naive_zone:Literal['UTC','Asia/Tokyo']='Asia/Tokyo'):
        if start and end and start>end:raise HTTPException(422,'開始日と終了日を確認してください。')
        return dict(user_id=user_id,start=start,end=end,keyword=keyword,page=page,size=size,naive_zone='Asia/Tokyo')
    @app.get('/api/admin/console/history',dependencies=admin)
    def all_history(kinds:list[str]|None=Query(default=None),sort:Literal['asc','desc']='desc',csv:bool=False,f=Depends(filters)):
        result=console().history(**f,kinds=kinds,sort=sort)
        if csv:return Response(csv_bytes(display_rows(result['rows'],f['naive_zone'])),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="history.csv"'})
        return result
    @app.get('/api/admin/console/records',dependencies=admin)
    def records(table:str,csv:bool=False,f=Depends(filters)):
        result=console().records(table,**f)
        if csv:return Response(csv_bytes(display_rows(result['rows'],f['naive_zone'])),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="records.csv"'})
        return result
