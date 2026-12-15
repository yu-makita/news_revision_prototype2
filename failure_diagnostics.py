"""Allowlisted failure codes only; never publish exception text or SDK payloads."""
import json
import logging

CODES=frozenset(('generation_failed','model_auth_failed','model_not_found','model_rate_limited','model_unavailable',
    'model_request_invalid','model_timeout','model_output_limit','model_response_blocked','model_empty_response',
    'model_output_invalid','model_output_length','news_ranking_incomplete','memory_reference_invalid','news_reference_invalid',
    'database_schema_missing','database_unavailable','database_busy','batch_disabled','configuration_invalid','generation_busy','news_fetch_failed'))


class ProcessingFailure(RuntimeError):
    def __init__(self,code,message='処理に失敗しました。保存済みのデータは保持されています。',*,slot=None,mode=None):
        super().__init__(message)
        self.error_code=code if code in CODES else 'generation_failed'
        self.slot=slot
        self.mode=mode


def failure_code(error):
    seen=set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        code=getattr(error,'error_code',None)
        if isinstance(code,str) and code in CODES and code!='generation_failed':return code
        status=getattr(error,'code',None) or getattr(error,'status_code',None)
        if type(status) is int:
            if status in (401,403):return 'model_auth_failed'
            if status==404:return 'model_not_found'
            if status==429:return 'model_rate_limited'
            if status==400:return 'model_request_invalid'
            if status in (500,502,503,504):return 'model_unavailable'
        sqlstate=getattr(error,'sqlstate',None)
        if sqlstate in ('42P01','42703'):return 'database_schema_missing'
        if sqlstate in ('53300','55P03','57014'):return 'database_busy'
        if isinstance(sqlstate,str) and sqlstate.startswith('08'):return 'database_unavailable'
        name=type(error).__name__
        if name in ('TimeoutError','TimeoutException','ReadTimeout','ConnectTimeout','PoolTimeout'):return 'model_timeout' if name!='PoolTimeout' else 'database_busy'
        if name in ('OperationalError','InterfaceError'):return 'database_unavailable'
        if name=='JSONDecodeError':return 'model_output_invalid'
        # Compare only exact application-owned messages. Never return arbitrary text.
        message=str(error)
        known={
            'Geminiの応答が出力上限で中断されました。再試行してください。':'model_output_limit',
            'Geminiから空の応答が返されました。':'model_empty_response',
            'Geminiから有効な応答が返されませんでした。':'model_empty_response',
            'Geminiの応答が正常に完了しませんでした。':'model_response_blocked',
            'GEMINI_API_KEY が設定されていません。':'model_auth_failed',
            'Candidate scoring incomplete':'news_ranking_incomplete',
            'Invalid string length':'model_output_length',
            'Unknown memory reference':'memory_reference_invalid',
            'Missing selected news reference':'news_reference_invalid',
            'Invalid structured response':'model_output_invalid',
            'Unexpected response fields':'model_output_invalid',
            'Invalid array length':'model_output_invalid',
            'guard: service_disabled':'batch_disabled',
            '処理中です。少し待って再試行してください。':'generation_busy',
        }
        if message in known:return known[message]
        if name=='ConnectionProtectionError' or message.startswith('guard: '):return 'configuration_invalid'
        error=error.__cause__ or error.__context__
    return 'generation_failed'


def log_failure(code,*,stage,slot=None,mode=None):
    record=dict(event='avatar_generation_failure',error_code=code if code in CODES else 'generation_failed',
                stage=stage if stage in ('batch','news_fetch','generation','configuration') else 'generation')
    if type(slot) is int and 1<=slot<=3:record['failed_slot']=slot
    if mode in ('daily','extra','growth','onishi'):record['mode']=mode
    logging.getLogger('shovelme.generation').error(json.dumps(record,ensure_ascii=True))
