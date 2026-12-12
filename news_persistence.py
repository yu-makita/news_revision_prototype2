"""Existing Streamlit news save paths, exposed without UI or session-state dependencies."""
def persist_confirmed_news(**kwargs):
    from correction_jobs import deferred_enabled
    from correction_persistence import save_news_correction,save_news_records
    from value_learning import schema_enabled
    if deferred_enabled():cid=save_news_correction(**kwargs)
    elif schema_enabled():cid=save_news_records(**kwargs)
    else:
        from database import save_correction,save_value_feedback
        from pinecone_client import save_memory
        from value_feedback import build_value_feedback_records,save_value_feedback_records
        k=kwargs;n=k['news'];r=k['response'];review=k['review']
        cid=save_correction(session_id=k['session_id'],user_id=k['user_id'],news_id=n['news_id'],opinion_candidates=k['opinion_candidates'],prediction=k['prediction'],selected_opinion_id=r['selected_opinion_id'],selected_opinion_text=r['selected_opinion_text'],correction_text=r['correction_text'],ai_generated_opinion=review['user_opinion'],user_final_opinion=k['final_opinion'],ai_difference_reason=review['difference_reason'],user_final_difference_reason=k['final_reason'])
        feedback=list(k['feedback_items'])
        if k['user_added']:feedback.append(dict(hypothesis_index=0,ai_hypothesis='',user_rating='',user_correction=k['user_added']))
        save_value_feedback(cid,k['user_id'],feedback)
        text=('【記事の話題】\n'+f"タイトル：{n.get('title','')}\nカテゴリ：{n.get('category','')}\n\n【記事の中心争点】\n{k['opinion_candidates'].get('main_issue','')}\n\n【記事の詳細要約】\n{n.get('ai_summary') or n.get('summary','')}\n\n【本人が最終確認した意見】\n{k['final_opinion']}\n\n【本人が確認した予測のずれの理由】\n{k['final_reason']}")
        save_memory(memory_id='correction-'+cid,user_id=k['user_id'],memory_type='correction',text=text,metadata=dict(correction_id=cid,session_id=k['session_id'],news_id=n['news_id'],selected_opinion_id=r['selected_opinion_id']))
        records=build_value_feedback_records(correction_id=cid,session_id=k['session_id'],source='news',context_title=n.get('title',''),news_id=n['news_id'],feedback_items=k['feedback_items'],user_added=k['user_added'],ai_difference_reason=review['difference_reason'],user_final_difference_reason=k['final_reason'])
        save_value_feedback_records(k['user_id'],records)
    from experiment_usage import record_completed_usage
    record_completed_usage(kwargs['user_id'],'news_answer',kwargs['session_id'],kwargs['news']['news_id'])
    return cid
