"""Read-only batch summaries from atomic, persisted value update pairs."""
import math
from .domain import VALUES


def numeric(profile,key):
    value=(profile or {}).get(key)
    return value if type(value) in (int,float) and math.isfinite(value) else None


def chain(rows):
    """Recover causal order even when DB timestamps tie; never bridge missing updates."""
    remaining=list(rows)
    changing=[r for r in remaining if r['before']!=r['after']]
    roots=[r for r in changing if not any(r is not other and r['before']==other['after'] for other in changing)]
    if changing and len(roots)!=1:return None
    first=(roots or remaining)[0];state=first['before'];ordered=[]
    while remaining:
        candidates=[r for r in remaining if r['before']==state]
        if not candidates:return None
        row=next((r for r in candidates if r['before']==r['after']),candidates[0])
        ordered.append(row);remaining.remove(row);state=row['after']
    return ordered


def batch_result(data,history):
    bid=data.get('latest_batch')
    if not bid:return None
    events=[e for e in data['feedback'] if e.get('batch_id')==bid and e.get('confirmed_at')]
    if not events:return None
    sources={e['source_id'] for e in events}
    audits=[r for r in history if r['source_id'] in sources]
    pending=sum(e.get('analysis_status') in ('pending','running') for e in events)
    failed=sum(e.get('analysis_status')=='failed' for e in events)
    complete=sum(e.get('analysis_status')=='done' for e in events)
    result=dict(batch_id=bid,counts=dict(total=len(events),corrections=sum(e['kind']=='correction' for e in events),affirmations=sum(e['kind']=='affirmation' for e in events),analysis_completed=complete,analysis_failed=failed),
                analysis_state='processing' if pending else 'failed' if failed else 'completed' if complete==len(events) else 'unknown',
                rag_state='failed' if any(e.get('rag_status')=='failed' for e in events) else 'completed' if all(e.get('rag_status') in ('done','not_applicable') for e in events) else 'blocked' if failed else 'processing',
                compared_events=len({r['source_id'] for r in audits}),update_state='saved' if audits else 'waiting' if pending else 'not_recorded',values=[],learned_points=[])
    if all(e.get('rag_status')=='not_applicable' for e in events):result['rag_state']='not_applicable'
    if all(e.get('learning_route',{}).get('person_model') is False for e in events) and not pending and not failed:result['analysis_state']='knowledge_only'
    for value in VALUES:
        pairs=[r for r in audits if r['value']==value]
        if not pairs:continue
        ordered=chain(pairs)
        before=ordered[0]['before'] if ordered else None
        after=ordered[-1]['after'] if ordered else None
        old_score,new_score=numeric(before,'score'),numeric(after,'score')
        old_learning,new_learning=numeric(before,'learning'),numeric(after,'learning')
        comparable=before is not None and after is not None and (before.get('learning_version') or 'legacy-1')==(after.get('learning_version') or 'legacy-1')
        score_delta=round(new_score-old_score,2) if old_score is not None and new_score is not None else None
        learning_delta=round(new_learning-old_learning,2) if comparable and old_learning is not None and new_learning is not None else None
        changed=score_delta not in (None,0) or learning_delta not in (None,0)
        result['values'].append(dict(value=value,before=before,after=after,score_delta=score_delta,learning_delta=learning_delta,learning_comparable=comparable,changed=changed,complete_chain=ordered is not None,
                                     note='' if ordered else '別の更新を挟んでいるため、今回の前後値としては合算できません。個別記録を確認してください。',event_updates=[dict(source_id=r['source_id'],created_at=r.get('created_at'),before=r['before'],after=r['after'],report=r.get('report')) for r in pairs]))
    for e in events:
        if e.get('analysis_status')!='done' or e.get('learning_route',{}).get('person_model') is False:continue
        analysis=e.get('analysis') or {}
        points=analysis.get('judgment_criteria') or ([analysis['summary']] if analysis.get('summary') else [])
        for text in points:
            if isinstance(text,str) and text.strip() and text not in result['learned_points']:result['learned_points'].append(text)
    return result
