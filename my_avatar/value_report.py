"""Saved analysis plus numerical traces; never asks an LLM to explain arithmetic."""
def value_report(value,before,after,metadata,evidence=None):
    evidence=evidence or {}
    analysis=evidence.get('analysis') or {}
    assessment=next((a for a in evidence.get('assessments',[]) if a['value']==value),None)
    context=evidence.get('comparison_context') or {}
    trace=(after or {}).get('calculation')
    sid=evidence.get('source_id')
    inputs=(trace or {}).get('score',{}).get('inputs',[])
    groups=(trace or {}).get('coverage',{}).get('groups',[])
    return dict(source_id=sid,kind=evidence.get('feedback_kind') or 'legacy',original_ai_text=context.get('original_ai_text'),user_text=evidence.get('text'),reason=evidence.get('reason'),
                comparison=analysis.get('comparison'),assessment=assessment,prior_profiles=context.get('prior_profiles',[]),prior_confirmed_evidence=context.get('prior_confirmed_evidence',[]),
                calculation=trace,config=(trace or {}).get('config') or (metadata or {}).get('learning_config'),
                novelty=dict(score_included=any(r['source_id']==sid for r in inputs),coverage_groups=[g for g in groups if sid in g['source_ids']]) if trace else None,
                before_factors={k:(before or {}).get(k) for k in ('q','d','c')},after_factors={k:(after or {}).get(k) for k in ('q','d','c')},
                note='' if context and trace else '旧記録に保存されていない差分分析・計算入力は復元や後付け分析をしていません。')
