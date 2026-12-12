"""Read-only integrated administrator console, sharing the Streamlit research reader."""
from access_control import require_admin
from research_data import ResearchReader,clean


class AdminService:
    def __init__(self,db,reader=None):self.reader=reader or ResearchReader(db)
    def directory(self,search='',page=1):
        require_admin();return clean(self.reader.participants(search,page))
    def profile(self,uid):
        require_admin()
        rows=self.reader.page('app.participants',user_id=uid,size=1)['rows']
        if not rows:raise ValueError('参加者が見つかりません。')
        style=self.reader.page('app.speech_style_profiles',user_id=uid,size=1)['rows'] if 'app.speech_style_profiles' in self.reader.catalog() else []
        return clean(dict(profile=rows[0],speech_style=style[0] if style else {'preset_id':'neutral'}))
    def usage(self,uid,zone='Asia/Tokyo'):
        require_admin()
        counts=self.reader.history_counts(uid,zone)
        snapshot=self.reader.experiment_usage(uid)
        latest=self.reader.history(user_id=uid,size=1,naive_zone=zone)['rows']
        return clean(dict(user_id=uid,news_recommendations=counts.get('ニュース提示',0),news_selections=counts.get('ニュース選択',0),
            news_opinion_records=counts.get('意見回答・訂正',0),dialogue_corrections=counts.get('対話訂正',0),
            avatar_conversations=counts.get('My Avatar対話',0),avatar_corrections=counts.get('My Avatar訂正',0),avatar_affirmations=counts.get('My Avatar肯定評価',0),avatar_versions=counts.get('My Avatar対話更新',0),
            imported_records=counts.get('実験評価データ取り込み',0)+counts.get('実験対話訂正文取り込み',0),
            last_recorded_at=latest[0]['event_at'] if latest else None,completed_usage=snapshot,
            note='保存済み記録の観測値。未保存の閲覧・対話は集計できません。最終日時は操作記録日時で、ログイン日時ではありません。'))
    def dashboard(self,zone='Asia/Tokyo'):
        require_admin();counts,latest=self.reader.dashboard(zone)
        for label,table in [('My Avatar対話数','app.avatar_conversations'),('My Avatar訂正数','app.avatar_corrections')]:
            counts[label]=self.reader.page(table,size=1)['total'] if table in self.reader.catalog() else None
        if 'app.avatar_workspaces' in self.reader.catalog():
            events=self.reader.history_counts(None,zone)
            counts['My Avatar訂正数']=events.get('My Avatar訂正',0)
            counts['My Avatar肯定評価数']=events.get('My Avatar肯定評価',0)
            counts['My Avatar更新・延長数']=events.get('My Avatar対話更新',0)
        return clean(dict(counts=counts,last_recorded_at=latest))
    def history(self,**filters):
        require_admin();return clean(self.reader.history(**filters))
    def catalog(self):
        require_admin();return list(self.reader.catalog())
    def records(self,table,**filters):
        require_admin();return clean(self.reader.page(table,**filters))
    def jobs(self):
        require_admin();return clean(self.reader.job_counts())
