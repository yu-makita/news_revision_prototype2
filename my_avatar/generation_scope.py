"""Request-local reuse only; never retain personal data between generations."""
import copy
from contextvars import ContextVar
from functools import wraps
_cache=ContextVar('avatar_generation_reads',default=None)

def generation_scope(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        token=_cache.set({})
        try:return fn(*args,**kwargs)
        finally:_cache.reset(token)
    return wrapped

def reuse_persona(fn):
    @wraps(fn)
    def wrapped(self,uid,*args,**kwargs):
        from access_control import require_owner
        require_owner(uid)
        cache=_cache.get()
        if cache is None:return fn(self,uid,*args,**kwargs)
        key=(id(self),fn.__name__,uid,args,tuple(sorted(kwargs.items())))
        if key not in cache:cache[key]=fn(self,uid,*args,**kwargs)
        return copy.deepcopy(cache[key])
    return wrapped
