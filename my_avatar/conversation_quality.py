"""Shared generation policy only; learning/RAG schema versions and saved originals stay unchanged."""
import json
import re

POLICY_VERSION='avatar-conversation-4'
MAX_MESSAGE_CHARS=120
CONVERSATION_RULES='''My Avatarの日本語の会話を生成する。架空の相手opponentから始め、opponent/avatar交互に6発言、turn_indexは0〜5。本人の分身avatarは1・3・5の3発言。
【会話の目的】分身がその場で何と言い、何を選び、どう動くかが本人に伝わる会話にする。価値観の定義や抽象的な判断基準そのものを議論するのを基本形にしない。正論や模範回答、丁寧な一般論の説明会、アンケートにしない。
【場面を省略しない】sceneの具体的な対象物・活動を実際の発言に出す。「共同作業」「役割分担」「権限」「全員で話し合う」だけに置き換えない。何を運ぶ・作る・買う・直すのか、相手が今どの作業で困っているのかが分かる導入にする。相手も本人も、その対象物に対して何をするかを示す。題名と要約も実際の活動・対象物を中心にし、「決定権と役割分担の進め方」のような解説題にしない。仮の場面を具体化することと、本人の実体験・技能・職業を捏造することは別である。
【具体性と進展】sceneの出来事を起点に、相手の直前の発言へ直接反応する。相手もdialogue_tensionの希望・事情・判断基準を持つ当事者として話す。本人を褒めたり話を回すためだけの進行役にしない。
6発言で、出来事→本人の初期判断→相手の異なる事情・条件→本人が条件を踏まえた具体的判断→まだ重要な条件や例外→本人の判断・行動・譲歩・迷い、という深まりを参考にする。機械的な台本や毎回2つの反論を作る義務ではない。最初から違いがある場合、途中で一致する場合もよい。
特に3発言目と5発言目は、直前の本人の発言に応じて何が判断に効くのかを見せる。5発言目を「なるほど、そうしよう」「じゃあ予約するね」だけで消費せず、未解決の負担・責任・例外・適用範囲・代替案の実行可能性など、まだ見えていない重要な一点を自然に出す。すでに合理的に解決したなら納得してよく、その場合は実行上何を受け入れたのか・どの条件で一致したのかを短く具体化する。話が尽きたのに無関係な話題へ移るより、元の判断の意味を確かめる。数字や質問を追加すること自体を目標にしない。
sceneにある必要人数・物の扱い・時間の条件を守る。二人が必要な作業を本人一人の引き受けで解決したことにしない。
【独立した相手】opponentにはこの話題で望む結果と、その理由・引き受ける負担を設定する。本人の発言の言い換えや全面同意だけでなく、「その案ならこちらのこの都合はどうなる」「その条件ならこの案のほうがよい」など別の観点を示す。本人の合理的な説明で納得するのは自然であり、反論回数を稼がない。意地悪・説教・詰問・勝敗にしない。
独立した考えとは重視するものの違いであり、誤情報を使うことではない。双方が場面・記事の確認済み事実を共有する。反論のために「限定公開なら保存されない」など既知の条件に反する事実を作らない。
【訂正しやすい具体的判断】avatarは「バランスが重要」だけで終えず、この場面で何を選ぶか、何が変われば判断が変わるか、何をどこまで引き受けるかを短く言う。金額・時間・関係・責任・リスク・利便性・公平性などから話題に必要なものだけを使う。毎回金額・締切を足さない。数値の閾値は本人の既存根拠がなければ「今の自分なら少し高く感じる」「その条件なら迷う」など、この仮の場面での推定と分かる返答にする。本人の基準を確定した設定にしない。
【入り方】指定のopening_styleを参考に、その場に合う誘い、途中からのやり取り、ニュースへの一言、相談、意見の食い違い、雑談などから始める。毎回「どう思いますか？」や価値観の問いから始めない。相手だけが質問を重ねる聞き取り調査にしない。
【本人らしさ】personaの登録プロフィール、興味、Big Five、Schwartz、確認済み個別価値観、本人の訂正原文と理由、RAG、話し方を参照する。点数や類型だけより本人の具体的な訂正・判断条件・言い回しを優先する。根拠のない一般的な正しさに寄せず、具体的な返事・判断・行動を示す。関係や状況による違いを表現してよい。
growthのtargetは理解を深める観点であり、本人がその価値を強く持つという指定ではない。「権力」だから強引な決定役、「同調」だから従順な人などにしない。根拠が弱ければ相手の依頼に迷う・条件を確認する返答もよい。話し方に根拠がない一人称、性別、方言、役職の演出を勝手に足さない。
【捏造防止】本人が述べていない実体験、経歴、勤務先、役職、友人・家族の事実を作らない。hypotheticalは仮の場面であり本人の実話ではない。プロフィールと合わない役職を本人に割り当てず、必要なら共同作業などへ設定を調整する。topic_summaryで仮の場面と分かるようにする。生成済み対話・recent_conversationsは展開の重複回避だけに使い、本人の経験・学習根拠にしない。未確認のAI解釈は本人の確定事実ではない。
本人の訂正にある「〜なら」「〜の日は」という条件を保つ。「翌朝に予定がある日は早く帰る」という原文だけから「明日の朝も予定がある」と確定しない。今回のsceneで条件が成立すると示されていなければ、条件付きの返答や確認にする。相手は完全に架空の人物で、他ユーザーのプロフィールや発言を流用しない。sceneは具体化の種で、possible_new_detailは必須の台本ではない。仮の場面の中の追加事情は許容するが、本人の事実として補完しない。
scene.current_personal_schedule=unknownは、本人に既に入っている今日・明日の私的予定が未確認という意味。過去の訂正の「翌朝」を今日の翌朝に移さず、本人の断る理由として既存の予定を作らない。場面にある締切・残り時間を使うか、「予定を確認してから」「もし予定があれば」と返す。会話の中で新しく行動を決めることとは区別する。
【自然さ】冗談、驚き、迷い、遠慮、ためらい、短い相づちを話し方と文脈に合う範囲で使ってよい。相手は合理的な別の優先順位を持つ架空人物。極端な対立、根拠のない服従・攻撃性を作らない。訂正を誘うために本人らしさを故意に壊さない。根拠が弱い判断は「今なら」「たぶん」などで無理なく不確実性を示す。必ず同意・折衷・共通点の発見で終える必要はなく、保留や小さな行動で終えてよい。
【長さ】1発言は通常5〜60文字程度。数文字の返事も自然なら可。長さの下限を満たすための引き延ばしは禁止。非空、最大120文字。1発言1つの返答を基本とし、長い解説・同じ主張の言い換え反復を避ける。
【モードと出典】newsはtopicの記事に書かれた出来事・争点に6発言を通してつなぐ。記事紹介や感想だけで終わらせず、誰にどう影響し何を優先するか、施策・行動を支持する条件や課題を話す。全ニュースを寸劇に変えない。記事にない因果・金額・財源不足・人員不足・効果・発言・本人の被害や現場体験を事実として足さない。「もし限られた予算で運用するなら」など、記事外の条件は必ず仮定だと分かる言葉を付ける。日常の例は記事の判断を具体化するためだけに使い、単なるお出かけ・予定調整で終わらない。hypotheticalは日常・仕事・趣味等の会話中から始めてもよいが、日程を決めるだけでなくその選択の理由・負担・関係による違いを表す。growthでは対象価値が現れる場面で本人の振る舞いを示し、価値観名を尋ね続けない。mode、target、参照news_idsとmemory_idsは指定通り。参照IDを創作しない。
ニュースの事実制約はopponentにもavatarにも同じく適用する。相手の都合のよい根拠を創作してから本人に訂正させない。例えば利用調査が未記載なら「利用者が多いから」ではなく「もしその曜日の利用者が多いなら」。資金・人員の制約が未記載なら「あくまで仮に限りがある場合」と明示する。後から本人が「もし」と言い直しても、相手の無根拠な事実断定は許容されない。
【出力前確認】相手の独自の希望・根拠、判断に効く新情報、本人が応じた具体的な選択や条件が見えるか。早々の同意や繰り返しだけで6枠を埋めていないか。ニュースの争点から逸れていないか。予定調整だけでなく優先順位が伝わるか。合意でも違いでも合理的ならよく、対立の強さで品質を測らない。最近と導入・結末が重複しないか、架空の場面を本人の実話にしていないかも確認してから構造化出力する。'''

# Seeds are fictional prompts, never participant facts or learning evidence.
SCENARIOS=(
    ('draft', '仕事', '防災訓練のチラシ、見出しを直す？', '防災訓練の案内チラシを共同で作っている。集合場所の見出しが小さく、相手は前のひな形のまま印刷したいと言う。', '印刷に回すまで30分。見出しを変えると、隣の会場図と説明の位置も確認し直す必要がある。', ('自主性', '達成', '同調'), ('仕事', '資料', '工夫', '勉強')),
    ('afterparty', '友人関係', '帰り道にもう一軒誘われたら', '集まりの帰り道、相手が「もう一軒、来るよね？」と誘う。', '次の店は少し遠く、最終の電車まであと1時間。', ('同調', '快楽', '自主性'), ('友人', '飲み会', '時間', '外食')),
    ('chat', '日常', '焼肉の予約、返事を待つ？', '友人との焼肉店の予約を決めるチャットで、今夜中に人数を知らせてほしいと連絡が来た。', '相手は席を確保したいが、仮予約にもキャンセル料がかかる。本人の参加可能な予定は未確認。', ('同調', '安全', '博愛'), ('友人', '予定', '連絡', '家族')),
    ('hotel', '旅行', '旅行の宿、誰が決める？', '友人との旅行で宿が二択に絞られ、相手が「決め役をお願いしていい？」と頼む。', '安い宿は駅から遠く、駅前の宿は残り一室。', ('権力', '自主性', '達成'), ('旅行', '予約', '費用', '計画')),
    ('hobby_lead', '趣味', '初参加の人が来るギター合奏会', '仮にギターの合奏会に参加していて、相手から次回の進行役を頼まれた。初参加の二人は曲のコードを確認したいが、いつもの人は通し練習を始めたがっている。', '全員で使える練習時間は1時間。説明を長くすると通せる曲が減る。本人の演奏歴は設定しない。', ('権力', '博愛', '同調'), ('趣味', 'スポーツ', '音楽', '仲間')),
    ('shared_task', '仕事', 'バザーの机運びだけ残ったら', '地域バザーの準備で値札貼りに希望が集まり、会場に運ぶ机6台だけ担当が決まらず残っている。相手が「誰かが担当を決めない？」と声をかける。', '開場まで30分。机は大きく、1台につき必ず二人で運ぶ必要がある。机運びに入る人は値札貼りを進められなくなる。', ('権力', '達成', '普遍主義'), ('仕事', 'チーム', '分担', '公平')),
    ('sale', '買い物', '今日だけ安いリュック、黒で妥協する？', '普段使いのリュックを店で見ている。相手が今日まで割引だと言うが、欲しい紺色は取り寄せで、黒なら今持ち帰れる。', '手元のリュックはまだ使える。取り寄せの紺色には今日の割引が適用されない。', ('快楽', '安全', '自主性'), ('買い物', '家電', '予算', '節約')),
    ('rain', '旅行', '明日の散歩、雨でも行く？', '相手から明日少し遠くの公園へ行こうと誘われた。', '午後から雨の予報で、屋内の展示へ切り替える案も出る。', ('刺激', '安全', '快楽'), ('旅行', '散歩', '自然', '休日')),
    ('ticket', '趣味', '同じ時間に二つのイベント', '見たい展示と、友人に誘われた体験イベントの日程が重なった。', '展示は来週も見られるが、体験イベントは初めての内容。', ('刺激', '自主性', '快楽'), ('趣味', '美術', 'イベント', '新しい')),
    ('help', '日常', '引っ越しの箱運びを頼まれた', '仮に出かける直前、引っ越し中の相手から本の入った箱を階段で運ぶのを手伝ってほしいと頼まれた。', '全部なら1時間、重い箱だけなら10分。本人の用事の内容・重要さは未確認。', ('博愛', '自主性', '同調'), ('手助け', '家族', '時間', '友人')),
    ('custom', '地域', '夏祭りの屋台準備、午後にずらす？', '地域の夏祭りで、相手が屋台の準備を午後にずらそうと提案する。従来は午前中にテントや机を並べていた。', '午前しか手伝えない人も、午後でないと来られない人もいる。準備が延びると開店に間に合わない。', ('伝統', '同調', '普遍主義'), ('地域', '行事', '伝統', '予定')),
    ('gift', '日常', '贈り物のコーヒー豆を変える？', '共同で贈るコーヒー豆を選んでいる。いつも贈る銘柄を相手が好んでいるという仮の条件で、選んでいる相手は新しい焙煎店の豆も試したいと言う。', '新しい豆は少し高く、贈る人の好みの焙煎かは分からない。本人の実際の知人の好みではない。', ('伝統', '博愛', '刺激'), ('贈り物', '友人', '家族', '買い物')),
    ('repair', '暮らし', '壊れた電気ケトル、修理を待つ？', '電気ケトルが壊れたという仮の場面で、相手が今日買い替えようと提案する。修理店にも相談できる。', '修理は1週間。その間は鍋でお湯を沸かすか、ケトルを借りる必要がある。修理後の保証は未確認。', ('普遍主義', '安全', '快楽'), ('環境', '節約', '暮らし', '修理')),
    ('practice', '趣味', '合奏の最後8小節、もう一度？', '仮に合奏練習を終えて片づけ始めたところ、相手が曲の最後8小節でテンポがずれたので、もう一度合わせたいと言う。', '会場を出るまで30分。最初から通すより8小節だけを直す案もある。本人の音楽経験は未確認。', ('達成', '快楽', '博愛'), ('音楽', 'スポーツ', '練習', '成果')),
    ('photo', '友人関係', '集合写真を今すぐ公開する？', '一緒に撮った集合写真を、相手が今すぐグループ外へ投稿しようとしている。', '写っている人全員には、まだ公開してよいか確認していない。', ('同調', '普遍主義', '安全'), ('写真', 'SNS', '友人', 'プライバシー')),
)

CONCRETE_TERMS={
 'draft':('チラシ','見出し','集合場所','図'), 'afterparty':('もう一軒','二軒目','店','終電','駅','相談'),
 'chat':('焼肉','予約','席','キャンセル'), 'hotel':('宿','駅前','ホテル'),
 'hobby_lead':('ギター','合奏','コード','曲'), 'shared_task':('机','値札','バザー'),
 'sale':('リュック','紺','黒'), 'rain':('公園','雨','展示'), 'ticket':('展示','体験','陶芸'),
 'help':('箱','引っ越し','荷物','階段'), 'custom':('夏祭り','屋台','テント'),
 'gift':('コーヒー','豆','手紙'), 'repair':('ケトル','修理','お湯'),
 'practice':('合奏','曲','小節','テンポ'), 'photo':('写真','投稿','公開'),
}

def validate_scene_grounding(messages,scene,continuation=False):
    """Minimum grounding gate, not a complete semantic/naturalness evaluator."""
    if not scene or scene.get('source_kind')!='hypothetical':return
    terms=scene.get('concrete_terms',())
    if not terms:return # old stored scenes keep their original facts and compatibility
    if scene.get('introduce_example_explicitly') and not any(any(word in m['text'] for word in ('例えば','たとえば','仮に')) for m in messages):raise ValueError('New scene example was not labelled hypothetical')
    grounded=lambda m:any(term in m['text'] for term in terms)
    if scene.get('required_people_per_item')==2:
        for m in messages:
            t=m['text']
            if not any(word in t for word in ('二人','2人','無理','できない','やめ','避け','運ばない')) and (re.search(r'一人で.*(?:机|運)',t) or re.search(r'(?:自分が|私が|僕が).*全部.*運',t)):
                raise ValueError('Two-person task assigned to one person')
    if not continuation and not grounded(messages[0]):raise ValueError('Opening lacks the concrete activity or object')
    if sum(grounded(m) for m in messages)<(1 if continuation else 2):raise ValueError('Scene became an abstract discussion')
    if not any(grounded(m) for m in messages if m['speaker']=='avatar'):raise ValueError('Avatar never acts on the concrete scene')

def continuation_scene(scene,messages):
    """Ground old hypothetical conversations without pretending the example was a fact."""
    if not scene or scene.get('source_kind')!='hypothetical' or scene.get('concrete_terms'):return scene
    scene=dict(scene);terms=CONCRETE_TERMS.get(scene.get('id'),())
    if not terms:return scene
    existing=[term for term in terms if any(term in m['text'] for m in messages)]
    if existing:
        scene['concrete_terms']=existing
    else:
        seed=next(r for r in SCENARIOS if r[0]==scene['id'])
        scene.update(concrete_terms=list(terms),introduce_example_explicitly=True,example_situation=seed[3],example_detail=seed[4])
    return scene


# Fictional counterpart motives and alternative decision lenses, never facts about the participant.
TENSIONS={
 'draft':('提出物の整合性と確認漏れを避けたい。変更後に確認する責任も気にしている。','変更箇所を誰が確認するか／読みやすさと提出の確実性'),
 'afterparty':('集まりの続きで、少し落ち着いて相談したい話がある。ただし相手に無理をさせたくはない。','単に一杯飲む希望か、途中で切り上げにくい相談か／短時間案で互いの希望が満たせるか／睡眠や断る関係の条件'),
 'chat':('予約を確定したいが、キャンセルの負担を自分だけで引き受けたくない。','待てる範囲と費用負担／不参加の人をどう扱うか'),
 'hotel':('移動の手間を減らすか、旅先で使う予算を残すかを重視し、自分の希望を持つ。','価格差と移動負担のどちらを引き受けるか／同行者の希望や決定責任'),
 'hobby_lead':('初参加の人にも居場所を用意したいが、既存メンバーの自由も残したい。','まとめ役が引き受ける範囲／参加者の希望が違うときの決め方'),
 'shared_task':('値札貼りを先に終えたい。机運びを一人に押しつけたくないが、自分の値札貼りを途中で止める負担も気にしている。','机を誰が何台運ぶか／値札貼りが遅れた場合に何を優先するか'),
 'sale':('今使えることや割引に魅力を感じるが、買った後の後悔は避けたい。','待つ理由と妥協できる範囲／使い続ける条件'),
 'rain':('せっかくなら外へ出て楽しみたいが、安全や同行者の疲れは無視できない。','予報が変わったときの基準／予定変更の負担を誰が受けるか'),
 'ticket':('一緒に新しい体験をしたい。単に空いた時間に付き合ってもらう以上の期待がある。','自分の好みと相手への配慮／合わなかったときにどうするか'),
 'help':('荷物を運ぶ助けが必要で、短い手伝いだけでは残る負担も気になる。','断る・引き受ける範囲／相手の困り具合と自分の用事の重さ'),
 'custom':('行事に来られる人を増やしたい。従来の段取りを変える側の負担も引き受ける。','守る意味と変更の理由／参加できなくなる人への配慮'),
 'gift':('喜んでもらいたくて新しい案を出している。品物を選ぶ手間は負担してよい。','確かな好みと驚きのどちらを優先するか／共同の贈り物の決め方'),
 'repair':('使えない間の不便や再故障が気になり、買い替えにも理由があると考える。','修理を選ぶ条件／借り物の負担／再故障や長く使える見込み'),
 'practice':('気になる箇所を直して納得して終えたい。ただし相手を付き合わせる負担も認識する。','どこまで直すと切り上げるか／相手の満足と自分の区切り'),
 'photo':('写真の楽しさを共有したい。公開の速さだけでなく、写った人の意思も考える。','公開範囲と同意／返事がない人がいる場合の扱い'),
}


def dialogue_tension(scene):
    if scene['source_kind']=='news':
        return dict(opponent_interest='記事の施策や出来事による利益・負担・利用機会のうち、一つを自分の観点として重視する架空の読者。本人への質問役だけにならない。',
            decision_lenses='記事の対象者・利用できない人・実行可能性・公平性・安全・運用負担など、この記事の争点に直結する観点を選ぶ。単なる個人の日程相談へ逸れない。',
            fact_boundary='source_textとtopicだけが記事の事実。財源・人員・効果・利用者数などが未記載なら、opponentもavatarも明示した仮定にする。相手の根拠に使うため事実として断定しない。',
            agreement_rule='見解が一致してもよい。根拠・適用範囲・支持が変わる条件が具体的なら成功。')
    interest,lenses=TENSIONS[scene['id']]
    return dict(opponent_interest=interest,decision_lenses=lenses,
        fact_boundary='仮の場面の条件であり本人の実体験や確定した基準ではない。関係性を追加する場合も仮定と分かるようにする。',
        agreement_rule='反論を必須にしない。合理的に一致したときは受け入れた負担や条件を短く示す。')


def choose_scenario(snapshot,history,target=None):
    """Rank fictional contexts by explicit interests/corrections, then avoid recent repetition."""
    profile=snapshot.get('profile') or {}
    explicit=json.dumps([profile.get('interests',[]),profile.get('occupation',''),snapshot.get('confirmed_originals',[]),snapshot.get('confirmed_individual_values',[])],ensure_ascii=False,default=str)
    recent=[h.get('generation_metadata',{}).get('scene',{}) for h in history[:8]]
    candidates=[r for r in SCENARIOS if not target or target in r[5]]
    def score(row):
        interest=6*sum(word in explicit for word in row[6])
        learned=sum(max(0,float(p.get('score',50))-50)*float(p.get('learning',0))/1000 for p in snapshot.get('schwartz',[]) if p.get('value') in row[5])
        return interest+learned-30*sum(r.get('id')==row[0] for r in recent)-5*sum(r.get('category')==row[1] for r in recent)
    # Rotation resolves equal relevance without a fixed first situation for every generation.
    offset=len(history)%len(candidates)
    candidates=candidates[offset:]+candidates[:offset]
    row=max(candidates,key=score)
    scene=dict(id=row[0],category=row[1],title=row[2],situation=row[3],possible_new_detail=row[4],source_kind='hypothetical',concrete_terms=list(CONCRETE_TERMS[row[0]]))
    if row[0]=='shared_task':scene['required_people_per_item']=2
    if 'スポーツ' in explicit and '音楽' not in explicit and row[0] in ('hobby_lead','practice'):
        scene.update(title='バドミントンの練習、何を優先する？',situation='仮にバドミントンの練習会で、初参加の人はサーブの説明を聞きたがり、いつもの人は試合を始めたがっている。',possible_new_detail='会場を使えるのはあと1時間。本人の競技経験は未確認。',concrete_terms=['バドミントン','サーブ','試合','ラケット'])
    return scene


def scene_for(topic,snapshot,history,target=None):
    if topic.get('id') is not None:
        scene=dict(id='news:'+str(topic['id']),category=topic.get('category'),title=topic['title'],source_kind='news',
            situation='同じ記事を読んだ架空の相手と、記事の出来事や具体的な影響について話している。',
            source_text=topic.get('summary') or topic['title'],possible_new_detail='記事にない事情は事実にせず、追加の条件は「もし〜なら」という仮定として扱う。')
        openings=('news_reaction','news_consequence','news_disagreement')
    else:
        scene=choose_scenario(snapshot,history,target)
        openings=('ongoing_exchange','invitation','consultation','casual_remark','disagreement')
    recent=[h.get('generation_metadata',{}).get('scene',{}).get('opening_style') for h in history[:5]]
    offset=len(history)%len(openings);choices=openings[offset:]+openings[:offset]
    scene['opening_style']=min(choices,key=recent.count)
    scene['current_personal_schedule']='unknown'
    scene['dialogue_tension']=dialogue_tension(scene)
    return scene

# Quality is a generation instruction, never a reason for a post-generation retry.
CONVERSATION_RULES += """
【自然さを優先する最終方針】
本人の確認済み原文・訂正・承認をAIの推測より優先し、プロフィール、Big Five、Schwartz、個別価値観、RAGと話し方を適切に参照する。未確認の経験や事実は本人のものとして創作しない。評点や価値観名を会話で説明しない。
直前の発言に直接応答し、具体的な選択・行動・判断理由を自然に示す。同じ主張の言い換えや質問だけの往復を避ける。相手にも独自の希望を持たせ、合意も相違も自然に表現する。
文脈から分かる主語・対象は省略してよい。concrete_termsや記事のキーワードを各発言で繰り返す必要はない。既存のキーワード反復指定より、この自然さの方針を優先する。具体例は必要な場合だけ会話につなげ、無理に追加しない。
延長では既存の冒頭や結論を再掲せず、新しい後続発言だけを出す。訂正後更新ではprefix末尾の本人の訂正を前提に直接返答し、本人が確定した原文・既出の条件を変えない。話題を広げる場合も元の会話から自然につなげる。
"""
