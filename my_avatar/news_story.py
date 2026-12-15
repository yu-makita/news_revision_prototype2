"""Free, article-grounded story generation; recommendation and learning are unchanged."""
from .conversation_quality import CONVERSATION_RULES,validate_scene_grounding
from .free_story import validate_setting

VERSION='news-free-story-1'
RULES='''【この出力の最優先】実記事の事実と、今回あなたが作る仮定を厳密に分ける。
basis=hypotheticalでは、最初の相手の発言を「もし」「仮に」「例えば」のいずれかで始め、場面全体が想像上の話だと分かるようにする。記事にないアプリ・イベント・役割・提供サービスを実在すると言わない。会話の途中で初めて仮定と明かす構成は禁止。
記事が発表だけなら、データの公開済み・ツールの存在・発売後の評判を確認済みの事実にしない。「公式だから何でも転載可」「ストアにあるから安全」「見るだけなら個人情報は問題ない」などの誤った断定を相手の意見として作らない。未確認の規約・公開方法・権限・品薄・運用条件は、もしそうならという仮定か未確認の懸念として扱う。
出力前に6発言を見直し、募集人数・締め切り・在庫・価格・データ利用条件など記事にない追加条件を断定していないか確認する。条件が必要なら、その発言自体を「もし〜なら」「〜の可能性があるなら」とし、hypothetical_assumptionsにも記録する。相手の発言にも同じ条件を適用する。
'''+CONVERSATION_RULES+'''
【ニュースからの自由な具体化】参照topicの実記事を起点に、今回の1出力でstoryと6発言をまとめて生成する。Pythonの固定場面やカテゴリーから選ばない。
記事に具体的な出来事・判断・利害があれば、その出来事を直接議論する（basis=article）。記事だけでは具体的な判断を観察しにくいなら、そこから自然につながる現実的な仮想場面を自由に考える（basis=hypothetical）。どちらを選んでもよく、比率や順番を固定しない。無理に日常生活へこじつけない。
article_anchorsには、記事タイトルまたはsummaryに実在する短い語句を1〜4個、そのまま抜き出す。会話全体として記事とのつながりを保ち、語句の反復自体を目的にしない。news_connectionは記事の何が今回の判断につながるかを短く示す。
storyには具体的な場所・物・出来事・相手との関係・問題・相手独自の希望を設定する。記事に場所がなければ架空の会話場所と明記する。story.concrete_termsは実際に会話で使う短い具体語を2〜6個。少なくとも2語はstoryのsetting/problem/opponent_goalにもそのまま含める。会話全体から状況と判断が伝わればよく、文脈上明らかな対象は省略してよい。長い製品の正式名称・日付・価格だけを具体語にせず、実際に判断する物や行動の対象も含める。概要だけを具体的にして発言を一般論に戻さない。
記事の事実と仮定を分ける。記事にない価格・期限・制度・効果・人物の経験や予定を記事の事実にしない。追加事情は「もし」「仮に」「例えば」などで仮定と分かるようにする。basis=hypotheticalなら、最初の2発言までに仮想の話だと明示し、hypothetical_assumptionsに仮定だけを記録する。basis=articleでも仮定の制約を足すなら明示する。実際の危険や誤情報を相手の独立性の代わりに作らない。
記事を直接話す場合も感想や紹介だけで終えず、誰に何が影響し、何を選ぶか、どんな条件なら判断が変わるかを具体化する。相手は独自の希望や事情を持ち、本人に即座に同意する進行役にしない。ただし合理的な合意や譲歩も許容し、対立を強制しない。
仮の場面では本人の実体験・職業・家族関係を捏造しない。personaはその状況での本人の返答・判断・口調の推定に使う。根拠が薄い判断は確定した本人の主張にしない。
news_idsをtopic_source_idsへ正しく引き継ぐ。referenced_memory_idsにはmemory_idsの値だけを完全一致で使う。persona中のsource_idやorigin_idは記憶の参照IDではない。memory_idsが空なら全発言のreferenced_memory_idsを[]にする。perspectiveは今回の具体的な争点、conflictは判断を必要にする事情。6発言、通常5〜60文字・最大120文字、本人3発言は維持する。
'''

def scene_from(data,topic):
    story=data['story']
    return dict(id='news:'+str(topic['id']),source_kind='news' if data['basis']=='article' else 'hypothetical',
        generation_method=VERSION,title=data['conversation_title'],category=topic.get('category'),
        situation=story['setting'],source_text=topic.get('summary') or topic['title'],news_connection=data['news_connection'],
        concrete_terms=story['concrete_terms'],current_personal_schedule='unknown',
        dialogue_tension=dict(opponent_interest=story['opponent_goal'],decision_lenses=data['perspective']),
        possible_new_detail=data['conflict'])

def validate(data,topic):
    article=topic['title']+'\n'+(topic.get('summary') or '')
    # Unlike a wholly invented growth story, concrete objects may be established
    # by the supplied article itself. Do not require repeating every fact in setting.
    validate_setting(dict(data,story=dict(data['story'],setting=data['story']['setting']+'\n'+article)))
    if not data['news_connection'].strip():raise ValueError('Missing news connection')
    anchors=data['article_anchors']
    if not anchors or any(len(a.strip())<2 or a not in article for a in anchors):raise ValueError('News anchors must come from the article')
    if not any(a in m['text'] for a in anchors for m in data['messages']):raise ValueError('Dialogue lost article connection')
    # Apply the same minimum concreteness gate to both article and fictional scenes.
    validate_scene_grounding(data['messages'],dict(scene_from(data,topic),source_kind='hypothetical'))
    if data['basis']=='hypothetical':
        if not data['hypothetical_assumptions'] or not any(any(w in m['text'] for w in ('例えば','たとえば','仮に','もし')) for m in data['messages'][:2]):raise ValueError('Hypothetical news scene must be labelled')
