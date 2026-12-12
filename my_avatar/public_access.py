"""Anonymous registration and exact ID lookup, using the existing storage contracts."""
import json,threading,uuid
from pathlib import Path
from access_control import api_principal,api_identity,actor
from speech_style import PRESETS

OPTIONS=json.loads(Path(__file__).with_name('registration_options.json').read_text(encoding='utf-8'))

def options():
    return dict(OPTIONS,speech_styles=[dict(id=k,label=v[0],example=v[1]) for k,v in PRESETS.items()])

class RegistrationConflict(ValueError):pass

def anonymous():
    if api_principal() not in (None,(None,False)) or actor() is not None:
        raise PermissionError('ログアウトしてから利用してください。')

def register_user(profile,rid,access_code=None,backend=None):
    anonymous()
    from database import register_user as save,get_spreadsheet,get_user
    backend=backend or get_spreadsheet()
    rid=str(uuid.UUID(rid)).replace('-','')
    with backend.transaction() as conn:
        # PostgresDatabase.transaction uses the same global write lock as Streamlit.
        existing=backend.registered_user(rid)
        if existing:
            with api_identity(existing):
                old=get_user(existing)
                expected={k:old.get(k) for k in profile}
                expected['age']=None if old.get('age') in (None,'') else int(old['age'])
                expected['occupation']=old.get('occupation') or None
                expected['big5']={k:None if v in (None,'') else int(v) for k,v in old['big5'].items()}
                normalized=dict(profile,occupation=profile.get('occupation') or None)
                if expected!=normalized:raise RegistrationConflict('この登録要求は別の入力内容に使用されています。登録画面を開き直してください。')
                if access_code is not None:
                    from participant_auth import verify_code
                    row=conn.execute('SELECT password_hash FROM private.participant_credentials WHERE user_id=%s',(existing,)).fetchone()
                    if not row or not verify_code(access_code,row[0]):raise RegistrationConflict('登録要求の入力内容が異なります。')
            return existing
        return save(profile,rid,access_code=access_code)

def recover(name,age,backend=None):
    anonymous()
    from participant_id_recovery import recover_participant_id
    return recover_participant_id(name,age,backend=backend)

class DemoAccess:
    """Only explicitly selected synthetic demo servers use this memory adapter."""
    def __init__(self,service):
        self.service=service;self.lock=threading.RLock();self.requests={};self.codes={}
        self.profiles={u:dict(display_name='デモ参加者'+str(i),age=30+i) for i,u in enumerate(service.store.convs,1)}
    def register(self,profile,rid,code=None):
        anonymous()
        with self.lock:
            if rid in self.requests:
                uid,old=self.requests[rid]
                if old!=profile:raise RegistrationConflict('同じ登録要求で異なる内容は保存できません。')
                return uid
            uid='P'+str(max(int(u[1:]) for u in self.profiles)+1)
            self.profiles[uid]=profile.copy();self.requests[rid]=(uid,profile.copy());self.codes[uid]=code
            for field,default in [('convs',[]),('cs',[]),('es',[]),('ps',[]),('js',{}),('us',[])]:getattr(self.service.store,field)[uid]=default.copy()
            self.service.store.locks[uid]=threading.RLock()
            return uid
    def recover(self,name,age):
        anonymous()
        from participant_id_recovery import RecoveryResult
        matches=[u for u,p in self.profiles.items() if p.get('display_name','').strip()==name.strip() and p.get('age')==age]
        return RecoveryResult('matched',matches[0]) if len(matches)==1 else RecoveryResult('not_found')
