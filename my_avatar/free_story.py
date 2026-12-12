"""Free story conditions for growth, with no scenario candidates or history scoring."""
from .conversation_quality import CONVERSATION_RULES,validate_scene_grounding

VERSION='free-growth-2'
STORY_RULES='''選択されたSchwartz価値観が自然に表れる具体的な仮想ストーリーを1つ自由に考える。会話はまだ生成しない。人物情報・過去の話題・RAGはこの段階では渡されない。
場所、架空の登場人物との関係、その場で起きている問題、相手の独自の希望が分かり、本人に具体的な選択が必要になるようにする。target_definitionに沿う側面をperspective、判断が必要な点をconflictに書く。targetを強く持つ本人という設定ではない。
場面候補・固定カテゴリーはない。日常生活、仕事、学校、趣味、友人や家族、買い物、地域活動などは題材の幅の例にすぎず、これら以外でもよい。あらかじめ候補一覧を作って選ばず、1つだけ自由に発想する。毎回異なる観点は不要、偶然同じ話題になるのも可。重複判定や過去との比較は不要。
価値観を直接質問する議論ではなく、現実にありそうな具体的な出来事にする。無理に珍しい場面や複雑な対立を作らない。予算を誰が承認するか・役割を誰に一任するかだけが基本形ではない。
登場人物の役割・関係は今回の仮想設定であり、本人の実際の役職・経験・友人・家族の事実としない。concrete_termsに、この物語で使う短い具体的名詞（2〜8文字程度）を2〜6個書く。少なくとも2個はsetting等に出す。「価値観」「決定権」等の抽象語だけにしない。'''
DIALOGUE_RULES=CONVERSATION_RULES.replace('最近と導入・結末が重複しないか、','')+'''
今回のstory/sceneは先に自由発想した仮のストーリーである。場所・対象・問題・相手の希望を保ち、人物情報・RAGの話題に場面を置き換えない。本人の根拠はこの場での返答・判断・口調の予測だけに使う。別場面の条件付きの訂正を普遍的な基準として断定しない。
perspectiveとtarget_definitionの関連が自然に見える会話にするが、価値観名・「統制」「権限」等の定義用語を連呼せず、場面の普通の言葉で選択や行動を表現する。storyの具体語を冒頭と複数の発言（本人を含む）にも自然に使う。
初期対話は6発言。storyを再設計したり再出力せず、指定された会話形式だけを返す。news_idsは空、topic_source_idsは必ず[]。memory_idsは各発言のreferenced_memory_idsでのみ参照する。過去のストーリーとの重複検査は不要。'''
VALUE_MEANINGS={
 '自主性':'自分で考え、選び、創造し、行動を決める独立性。単なる気まぐれとは区別する。',
 '刺激':'新しさ、挑戦、変化や刺激を求めること。無謀さを強制しない。',
 '快楽':'自分の楽しみ、喜び、心地よさを大切にすること。単なる効率とは区別する。',
 '達成':'能力を発揮し、社会的な基準で成果・成功を得ること。支配や単なる多忙と同一視しない。',
 '権力':'社会的地位、意思決定権、他者への影響力、資源の管理・統制。単なる責任感、手伝い、役割分担や効率と同一視しない。',
 '安全':'自分・身近な人・社会の安全、安定、調和や安心を守ること。従順さと同一視しない。',
 '同調':'他者を害する行動や期待・規範に反する衝動を抑えること。単なる親切や伝統維持と同一視しない。',
 '伝統':'文化・宗教・集団から受け継がれた慣習や考えを尊重し受け入れること。単に変更が面倒なだけとは区別する。',
 '博愛':'身近な人々の幸福を守り高めること。地位や自分の利益の獲得とは区別する。',
 '普遍主義':'すべての人々と自然の理解、寛容、公正、保護を大切にすること。身内への配慮だけに限定しない。',
}
RULES='''【今回の最優先タスク：題材の独立発想】まずtarget_definitionだけを手掛かりに、現実にありそうな新しいストーリーを自由に発想してstoryを出力し、その場面での6発言を続けて生成する。これは1回の出力内で行い、複数候補は出さない。
personaのinterests、訂正原文、RAGに現れる出来事・活動・物は、ストーリーの題材指定ではない。これらを今回の場所・題材を選ぶ理由にせず、storyを決めた後の本人の返答・判断・口調の予測に用いる。旅行の記憶が渡されても旅行の再現を求めていない。
対象価値の同じ側面を扱ってよいが、特定の状況や「全権を一任するか」のような同じ筋書きを基本形に固定しない。権力も、意思決定権だけでなく地位・他者への影響力・資源をどう扱うか等、その意味のどこに着目してもよい。毎回別の側面にする義務はない。'''+CONVERSATION_RULES.replace('最近と導入・結末が重複しないか、','')+'''
【自由な深掘りストーリー】ストーリーの設定と6発言を今回の1出力で同時に考える。Pythonから場面候補やカテゴリー選択肢は与えない。storyとsceneは、今回あなたが考える同一の仮想的な場面を指す。
具体的な場所、架空の相手との関係、いま起きている問題、判断が必要な事情、相手独自の希望をstoryに設定し、それを実際の6発言にも出す。perspectiveはtarget_definitionに沿う側面、conflictは判断の必要な状況。対象価値を強く支持する本人と決めつけない。
仕事、学校、友人、家族、趣味、買い物、日常生活、地域活動などは幅広さの例であり、必須カテゴリーや毎回選ぶ固定候補ではない。これ以外でも現実にありそうな自然な出来事を自由に考える。少数の同じ設定に自分を縛らず、無理に珍しい・複雑な話にしない。同じ観点を別の場面から観察してよく、偶然同じ題材になることも許容する。過去との類似度評価・重複検査・候補の大量生成は不要。
personaの過去の訂正・RAGに多い話題を、今回の題材指定だと解釈しない。題材は幅広く自由に決め、本人の情報はその場での返答・判断・口調の予測に使う。過去の条件付きの経験や判断を今回の本人の実話・予定に移し替えない。
最初に今回の場所・活動・問題を独立に発想し、その後に本人の判断傾向を応用する。人物根拠に出てくる物や場面をそのまま物語の出発点にコピーしない。旅行の訂正が参考データにあっても、旅行を次の題材として要求されているわけではない。
story.concrete_termsには今回の活動・物・場所を表す短い名詞を2〜6個書く。長い名詞句を避け2〜8文字程度の単語とし、会話で実際に使う単語を選ぶ。その語はstoryの設定に含め、冒頭と複数の発言（本人の発言を含む）にも自然に登場させる。「判断」「価値観」「問題」「役割」「決定権」だけを具体語にしない。概要だけが具体的で実際の会話が一般論になるのを避ける。
news_idsは空でありtopic_source_idsは必ず[]にする。RAGのmemory_idsはmessagesのreferenced_memory_idsにのみ使い、記事IDの欄に入れない。
本人の3発言は自然で短く、会話の中で実際に選ぶ・断る・依頼する・条件を付ける等の判断を示す。相手は独自の事情から反応し、即座の同意だけで終わらせない。targetの価値観名や定義を尋ね続けない。ニュース記事を使う指定ではなく、仮想の場面である。'''

def scene_from(data):
    story=data['story']
    terms=list(dict.fromkeys([*story['concrete_terms'],*(t for phrase in story['concrete_terms'] for t in phrase.split('の') if len(t)>=2)]))
    return dict(id='free-growth',source_kind='hypothetical',generation_method=VERSION,title=data['conversation_title'],category=story['domain'],
                situation=story['setting'],place=story['place'],relationship=story['relationship'],possible_new_detail=data['conflict'],concrete_terms=terms,
                current_personal_schedule='unknown',dialogue_tension=dict(opponent_interest=story['opponent_goal'],decision_lenses=data['perspective']))

def validate_setting(data):
    for key in ('perspective','conflict'):
        if not data[key].strip():raise ValueError('Missing free story field')
    story=data['story']
    if any(not story[k].strip() for k in ('setting','place','relationship','problem','opponent_goal','domain')):raise ValueError('Missing concrete story setting')
    terms=story['concrete_terms']
    context=' '.join(story[k] for k in ('setting','place','relationship','problem','opponent_goal'))
    if not 2<=len(terms)<=6 or len(set(terms))!=len(terms) or any(not t.strip() or len(t)>30 for t in terms) or sum(t in context for t in terms)<2:raise ValueError('Invalid story anchors')

def validate_story(data):
    validate_setting(data)
    validate_scene_grounding(data['messages'],scene_from(data))
