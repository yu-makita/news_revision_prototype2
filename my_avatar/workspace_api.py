"""Authenticated explicit feedback and versioned generation endpoints."""
from typing import Literal
from uuid import UUID
from fastapi import Depends, BackgroundTasks
from pydantic import BaseModel,ConfigDict,Field
from .workspace import workspace,WorkspaceConflict
from access_control import require_owner

class Input(BaseModel):model_config=ConfigDict(extra='forbid')
class Feedback(Input):
    compact:bool=False
    version_id:UUID
    message_id:str=Field(min_length=1,max_length=120)
    kind:Literal['affirmation','correction']
    text:str=Field(default='',max_length=4000)
    reason:str=Field(default='',max_length=4000)
    request_id:UUID
class Confirm(Input):event_ids:list[UUID]=Field(min_length=1,max_length=200)
class Generate(Input):
    compact:bool=False
    correction_id:str|None=Field(default=None,max_length=120)
    version_id:UUID
    request_id:UUID
    kind:Literal['extend','revise']
    message_id:str|None=Field(default=None,max_length=120)
    branch:bool=False
class Suggest(Input):
    version_id:UUID
    message_id:str=Field(min_length=1,max_length=120)

def register(app,service,participant,safely):
    from .api import private_error
    @app.exception_handler(WorkspaceConflict)
    async def conflict(request,exc):return private_error(str(exc),409)
    @app.post('/api/conversations/{cid}/feedback')
    def feedback(cid:UUID,body:Feedback,uid=Depends(participant)):
        return workspace(service).stage(uid,str(cid),str(body.version_id),body.message_id,body.kind,body.text,body.reason,str(body.request_id),compact=body.compact)
    @app.post('/api/conversations/{cid}/learning/confirm')
    def confirm(cid:UUID,body:Confirm,tasks:BackgroundTasks,uid=Depends(participant)):
        value=workspace(service).confirm(uid,str(cid),[str(i) for i in body.event_ids])
        tasks.add_task(safely,service.process,uid)
        return value
    @app.delete('/api/conversations/{cid}/feedback/{eid}')
    def cancel(cid:UUID,eid:UUID,uid=Depends(participant)):
        return workspace(service).cancel(uid,str(cid),str(eid))
    @app.post('/api/conversations/{cid}/versions')
    def generate(cid:UUID,body:Generate,uid=Depends(participant)):
        return workspace(service).generate(uid,str(cid),str(body.version_id),str(body.request_id),body.kind,body.message_id,body.branch,compact=body.compact,correction_id=body.correction_id)
    @app.post('/api/conversations/{cid}/feedback/suggestions')
    def suggestions(cid:UUID,body:Suggest,uid=Depends(participant)):
        return workspace(service).suggestions(uid,str(cid),str(body.version_id),body.message_id)
    @app.get('/api/values/history')
    def history(uid=Depends(participant)):
        require_owner(uid);return service.store.learning_history(uid)
