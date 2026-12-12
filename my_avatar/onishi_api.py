"""Administrator-only company knowledge routes; never trust client company IDs."""
import hashlib
from typing import Literal
from uuid import UUID
from datetime import date
from fastapi import Depends,Query,Request,HTTPException
from pydantic import BaseModel,ConfigDict,Field
from .tacit import TacitMigrationRequired
from .tacit_admin import knowledge_service

class Body(BaseModel):model_config=ConfigDict(extra='forbid')
class Organize(Body):source_keys:list[str]=Field(min_length=1,max_length=20)
class Content(Body):
    title:str=Field(min_length=1,max_length=200)
    content:str=Field(min_length=1,max_length=8000)
    domains:list[Literal['工程・品質','材料・設備','効率・改善','安全・現場運用','その他']]=Field(min_length=1,max_length=5)
    tags:list[str]=Field(default_factory=list,max_length=20)
    claim_type:Literal['unspecified','experience','hypothesis','measured','verified']='unspecified'
    conditions:str=Field(default='',max_length=2000)
    details:dict[str,str|None]=Field(default_factory=dict,max_length=6)
class Decision(Body):
    status:Literal['confirmed','hold','rejected']
    action:Literal['new','append','update','link','contrast']='new'
    target_id:UUID|None=None
    content:Content
    conditions_reviewed:bool=False
    note:str=Field(default='',max_length=2000)

def register(app,service,participant,administrator):
    admin=[Depends(administrator)]
    @app.exception_handler(TacitMigrationRequired)
    async def migration_required(request,error):
        from .api import private_error
        return private_error(str(error),409)
    def actor(request):return 'admin-session:'+hashlib.sha256(request.state.token.encode()).hexdigest()[:16]
    @app.get('/api/admin/onishi',dependencies=admin)
    def overview(user_id:str='',search:str=Query(default='',max_length=200),status:Literal['','未整理','整理中','整理済み']='',start:date|None=None,end:date|None=None,page:int=Query(default=1,ge=1),size:int=Query(default=50,ge=1,le=100)):
        if start and end and start>end:raise HTTPException(422,'開始日と終了日を確認してください。')
        return knowledge_service(service).overview(user_id,search,status,start.isoformat() if start else '',end.isoformat() if end else '',page,size)
    @app.post('/api/admin/onishi/organize',dependencies=admin)
    def organize(body:Organize,request:Request):return knowledge_service(service).organize(body.source_keys,actor(request))
    @app.post('/api/admin/onishi/reviews/{review_id}/proposals/{proposal_id}',dependencies=admin)
    def decide(review_id:UUID,proposal_id:UUID,body:Decision,request:Request):
        return knowledge_service(service).decide(str(review_id),str(proposal_id),body.model_dump(mode='json'),actor(request))
    @app.post('/api/admin/onishi/reviews/{review_id}/proposals/{proposal_id}/recompare',dependencies=admin)
    def recompare(review_id:UUID,proposal_id:UUID,request:Request):
        return knowledge_service(service).recompare(str(review_id),str(proposal_id),actor(request))
    @app.get('/api/onishi/knowledge',dependencies=admin)
    def retired_list():raise HTTPException(410,'業務ノウハウは管理コンソールで管理します。')
    @app.post('/api/onishi/knowledge/{kid}/{action}',dependencies=admin)
    def retired_decision(kid:UUID,action:str):raise HTTPException(410,'業務ノウハウは管理コンソールで管理します。')
