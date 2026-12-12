"""Server-owned news workflow using the same generators and persistence as Streamlit."""
import copy
import json
import uuid
from contextlib import contextmanager
from access_control import require_owner
from .domain import fingerprint


class NewsFlows:
    def __init__(self,db):self.db=db
    @contextmanager
    def locked(self,uid,fid):
        require_owner(uid,write=True)
        with self.db.connection() as conn:
            key=int(fingerprint(['news-api',uid,fid])[:15],16)
            if not conn.execute('SELECT pg_try_advisory_lock(%s)',(key,)).fetchone()[0]:
                raise ValueError('処理中です。再試行してください。')
            try:yield
            finally:conn.execute('SELECT pg_advisory_unlock(%s)',(key,))
    def get(self,uid,fid):
        require_owner(uid)
        with self.db.connection() as conn:
            row=conn.execute('SELECT payload FROM private.news_api_flows WHERE user_id=%s AND flow_id=%s',(uid,fid)).fetchone()
        return row[0] if row else None
    def put(self,uid,fid,data):
        require_owner(uid,write=True)
        with self.db.transaction() as conn:
            row=conn.execute('''INSERT INTO private.news_api_flows(flow_id,user_id,payload) VALUES(%s,%s,%s::jsonb)
                ON CONFLICT(flow_id) DO UPDATE SET payload=EXCLUDED.payload,updated_at=now()
                WHERE private.news_api_flows.user_id=EXCLUDED.user_id RETURNING user_id''',(fid,uid,json.dumps(data,ensure_ascii=False,default=str))).fetchone()
            if not row:raise ValueError('要求IDが使用されています。')
    def recent(self,uid):
        require_owner(uid)
        with self.db.connection() as conn:
            return [dict(id=str(r[0]),created_at=str(r[1]),stage=r[2]) for r in conn.execute("SELECT flow_id,created_at,payload->>'stage' FROM private.news_api_flows WHERE user_id=%s ORDER BY created_at DESC LIMIT 50",(uid,)).fetchall()]


class NewsService:
    def __init__(self,db,flows=None):self.db=db;self.flows=flows or NewsFlows(db)
    def _load(self,uid,fid):
        require_owner(uid)
        row=self.flows.get(uid,fid)
        if not row:raise ValueError('フローが見つかりません。')
        return row
    def get(self,uid,fid):
        row=self._load(uid,fid)
        result={k:copy.deepcopy(v) for k,v in row.items() if k!='frozen'}
        result['confirmed_input']=copy.deepcopy(row.get('frozen'))
        return result
    def recommend(self,uid,fid):
        require_owner(uid,write=True)
        with self.flows.locked(uid,fid):
            if self.flows.get(uid,fid):return self.get(uid,fid)
            result=self.make_recommendation(uid)
            data=dict(id=fid,session_id='S-'+uuid.UUID(fid).hex.upper(),stage='recommended',result=result)
            # Snapshot and original presentations commit together. No new research format.
            with self.db.transaction():
                self.present(uid,data)
                self.flows.put(uid,fid,data)
            return self.get(uid,fid)
    def make_recommendation(self,uid):
        from database import get_all_daily_news,get_selected_news_ids,get_user
        from pages.home_page import select_balanced_10_news
        from news_recommender import recommend_from_saved_news
        candidates=select_balanced_10_news(get_all_daily_news(),get_selected_news_ids(uid),target_count=9)
        if len(candidates)<9:raise ValueError('未読の保存済みニュースが9件必要です。')
        return recommend_from_saved_news(news_list=candidates,user_profile=get_user(uid),user_id=uid)
    def present(self,uid,data):
        from database import save_news_history
        result=data['result'];save_news_history(uid,[result['recommended_news'],*result['other_news']],data['session_id'])
    def select(self,uid,fid,news_id):
        with self.flows.locked(uid,fid):
            data=self._load(uid,fid)
            if data['stage']!='recommended':
                if data.get('selected_id')!=news_id:raise ValueError('選択済みです。別の推薦を開始してください。')
                if data.get('selection_rag')!='done':
                    try:self.selection_memory(uid,data);data['selection_rag']='done'
                    except Exception:data['selection_rag']='failed'
                    self.flows.put(uid,fid,data)
                return self.get(uid,fid)
            result=data['result'];articles=[result['recommended_news'],*result['other_news']]
            selected=next((n for n in articles if str(n['news_id'])==news_id),None)
            if news_id!='__NONE__' and not selected:raise ValueError('提示記事から選択してください。')
            with self.db.transaction():
                self.save_selection(uid,data,selected)
                data.update(selected_id=news_id,news=selected,stage='selected' if selected else 'none')
                self.flows.put(uid,fid,data)
            # Selection original is durable even if its RAG projection fails.
            try:self.selection_memory(uid,data);data['selection_rag']='done'
            except Exception:data['selection_rag']='failed'
            self.flows.put(uid,fid,data)
            return self.get(uid,fid)
    def save_selection(self,uid,data,selected):
        from database import save_session
        save_session(data['session_id'],uid,data['result']['recommended_news']['news_id'],str(selected['news_id']) if selected else '',selected is None)
    def selection_memory(self,uid,data):
        from news_selection_memory import save_selection_memory
        save_selection_memory(uid,data['session_id'],[data['result']['recommended_news'],*data['result']['other_news']],data['result']['recommended_news'],data['selected_id'])
    def predict(self,uid,fid):
        with self.flows.locked(uid,fid):
            data=self._load(uid,fid)
            if data['stage'] in ('predicted','review','saved'):return self.get(uid,fid)
            if data['stage']!='selected':raise ValueError('記事を選択してください。')
            candidates,prediction=self.make_prediction(uid,data['news'])
            data.update(candidates=candidates,prediction=prediction,stage='predicted')
            self.flows.put(uid,fid,data);return self.get(uid,fid)
    def make_prediction(self,uid,news):
        from opinion_generator import generate_opinion_candidates,predict_user_opinion
        candidates=generate_opinion_candidates(news)
        return candidates,predict_user_opinion(uid,news,candidates)
    def review(self,uid,fid,selected_id,text):
        from opinion_structure import opinion_options
        with self.flows.locked(uid,fid):
            data=self._load(uid,fid)
            if data['stage'] not in ('predicted','review') or data.get('frozen'):raise ValueError('予測を準備してください。')
            options=opinion_options(data['candidates'])
            if selected_id!='none' and selected_id not in options:raise ValueError('候補を選んでください。')
            if selected_id=='none' and not text.strip():raise ValueError('本人の意見を入力してください。')
            response=dict(selected_opinion_id=selected_id,selected_opinion_text=options.get(selected_id,''),correction_text=text.strip())
            review=self.make_review(uid,data,response)
            data.update(response=response,review=review,stage='review')
            self.flows.put(uid,fid,data);return self.get(uid,fid)
    def make_review(self,uid,data,response):
        from review_generator import generate_review
        from database import get_speech_style
        return generate_review(news=data['news'],prediction=data['prediction'],opinion_candidates=data['candidates'],speech_style_id=get_speech_style(uid)['preset_id'],**response)
    def save(self,uid,fid,final_opinion,reason,category,ratings,user_added):
        from news_feedback import REASON_CATEGORIES
        from value_feedback import validate_value_feedback
        with self.flows.locked(uid,fid):
            data=self.flows.get(uid,fid)
            if not data or data['stage'] not in ('review','saved'):raise ValueError('確認画面が必要です。')
            tendencies=data['prediction'].get('inferred_tendencies',[])
            if len(ratings)!=len(tendencies) or not final_opinion.strip():raise ValueError('意見と全ての仮説評価を入力してください。')
            if category is not None and category not in REASON_CATEGORIES:raise ValueError('理由カテゴリが不正です。')
            feedback=[dict(hypothesis_index=i+1,ai_hypothesis=str(t),user_rating=r['rating'],user_correction=r.get('correction','').strip() if r['rating'] in ('一部合っている','違う') else '') for i,(t,r) in enumerate(zip(tendencies,ratings))]
            validate_value_feedback(feedback)
            inputs=dict(final_opinion=final_opinion.strip(),final_reason=reason.strip(),feedback_items=feedback,user_added=user_added.strip(),participant_feedback=dict(category=category,text=reason.strip()))
            if data.get('frozen') and data['frozen']!=inputs:raise ValueError('確定した入力は変更できません。同じ内容で再試行してください。')
            if data['stage']=='saved':return self.get(uid,fid)
            data['frozen']=inputs;self.flows.put(uid,fid,data)
            cid=self.persist(uid,data,inputs)
            data.update(stage='saved',correction_id=cid);self.flows.put(uid,fid,data)
            return self.get(uid,fid)
    def persist(self,uid,data,inputs):
        from news_persistence import persist_confirmed_news
        candidates=dict(data['candidates'],participant_feedback=inputs['participant_feedback'])
        return persist_confirmed_news(user_id=uid,session_id=data['session_id'],news=data['news'],opinion_candidates=candidates,prediction=data['prediction'],response=data['response'],review=data['review'],**{k:v for k,v in inputs.items() if k!='participant_feedback'})
    def learning(self,uid,fid):
        data=self._load(uid,fid)
        if data['stage']!='saved':raise ValueError('保存済みの回答が必要です。')
        from .news_learning import result
        return result(self.db,uid,data['correction_id'])
    def retry_learning(self,uid,fid):
        data=self._load(uid,fid)
        if data['stage']!='saved':raise ValueError('保存済みの回答が必要です。')
        from correction_jobs import CorrectionJobs
        CorrectionJobs(self.db).retry(uid,data['correction_id'])
        return self.learning(uid,fid)
    def history(self,uid):
        require_owner(uid)
        flows=[]
        titles={str(r.get('news_id')):r.get('title','ニュース') for r in self.db.records('news_history',uid) if r.get('news_id')}
        for f in self.flows.recent(uid):
            data=self._load(uid,f['id'])
            for n in [data['result']['recommended_news'],*data['result']['other_news']]:titles[str(n['news_id'])]=n.get('title','ニュース')
            flows.append(dict(f,title=(data.get('news') or data['result']['recommended_news']).get('title','ニュース')))
        selections=[dict(r,title=titles.get(str(r.get('selected_news_id')),'ニュースの選択')) for r in self.db.records('sessions',uid)]
        feedback=self.db.records('value_feedback',uid)
        corrections=[dict(r,title=titles.get(str(r.get('news_id')),'ニュースの回答'),evaluations=[dict(hypothesis=v.get('ai_hypothesis',''),rating=v.get('user_rating',''),text=v.get('user_correction','')) for v in feedback if v.get('correction_id')==r.get('correction_id')]) for r in self.db.records('corrections',uid)]
        return dict(flows=flows,selections=selections,corrections=corrections)
