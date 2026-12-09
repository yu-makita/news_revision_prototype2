"""Read-first Streamlit interface. Generation happens only on explicit actions/first fallback."""
import html
import uuid
from datetime import datetime
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
from .domain import VALUES, JST, day_jst
from .engine import AvatarEngine

ring = components.declare_component('avatar_value_ring', path=str(Path(__file__).parent / 'ring'))
LABELS = {'daily':'今日のイチオシ','growth':'AIを成長させる','extra':'別の対話'}


def display_time(value):
    parsed=value if isinstance(value,datetime) else datetime.fromisoformat(value)
    return parsed.astimezone(JST).strftime('%Y/%m/%d %H:%M')


def navigate(page, cid=None):
    st.session_state.avatar_page = page
    if cid:
        st.session_state.avatar_conversation = cid
    st.rerun()


def generate(engine, uid, mode, target=None):
    try:
        with st.spinner('あなたの分身の対話を用意しています…'):
            conversation = engine.generate(uid, mode, target)
        navigate('対話', conversation['id'])
    except Exception:
        st.error('対話を用意できませんでした。保存済みデータは保持されています。時間をおいて再試行してください。')


def bubble(message, opponent):
    mine = message['speaker']=='avatar'
    name = 'あなたの分身AI' if mine else opponent['name']
    st.markdown(f'<div class="avatar-bubble {"mine" if mine else "other"}"><small>{html.escape(name)}</small><p>{html.escape(message["text"])}</p></div>', unsafe_allow_html=True)


def correction_editor(engine, uid, conversation):
    turn = st.session_state.get('avatar_edit_turn')
    if st.session_state.get('avatar_edit_conversation') != conversation['id'] or turn not in (1,3,5):
        return
    prefix = f'avatar_draft_{conversation["id"]}_{turn}'
    # Detached keys are preserved by render() even while widgets are absent.
    st.session_state.setdefault(prefix + '_request', str(uuid.uuid4()))
    with st.container(border=True):
        st.subheader('発言を訂正')
        st.write(conversation['messages'][turn]['text'])
        st.text_area('あなたならなんと言いますか？', key=prefix + '_text', height=140)
        st.text_area('理由・補足（任意）', key=prefix + '_reason')
        if st.button('AIに回答候補を考えてもらう', key=prefix + '_suggest'):
            try:
                with st.spinner('回答候補を考えています…'):
                    st.session_state[prefix + '_options'] = engine.suggestions(uid,conversation['id'],turn)
            except Exception:
                st.error('候補を取得できませんでした。自由に入力して訂正できます。')
        def select(text):
            st.session_state[prefix + '_text'] = text
        for i, option in enumerate(st.session_state.get(prefix + '_options', [])):
            st.button(option, key=prefix + f'_option_{i}', on_click=select, args=(option,), width='stretch')
        st.caption('候補は提案です。「訂正を保存」を押したときだけ本人の情報として保存します。')
        if st.button('訂正を保存', type='primary', key=prefix + '_save'):
            try:
                correction_id = engine.store.save_correction(uid, conversation['id'], turn,
                    st.session_state.get(prefix+'_text',''), st.session_state.get(prefix+'_reason',''), st.session_state[prefix+'_request'])
            except Exception:
                st.error('保存できませんでした。入力を保持しています。内容を確認して再試行してください。')
            else:
                st.session_state.avatar_saved_notice = '訂正を保存しました。'
                st.session_state.pop('avatar_edit_turn',None)
                st.session_state[prefix+'_request'] = str(uuid.uuid4())
                # Original is committed before any analysis or embedding request.
                try:
                    with st.spinner('AIが今回の訂正から学んでいます…'):
                        engine.process_corrections(uid)
                except Exception:
                    pass
                st.rerun()
        if st.button('閉じる', key=prefix+'_close'):
            st.session_state.pop('avatar_edit_turn',None)
            st.rerun()


def home(engine, uid):
    st.title('今日のあなたの分身は？')
    st.write('AI同士の会話から、新しい発見を。')
    today = engine.store.daily(uid, day_jst())
    with st.container(border=True):
        st.caption('今日のイチオシ')
        if today:
            st.subheader(today['conversation_title'])
            st.caption(today['opponent_profile']['role'] + ' · ' + today['opponent_profile']['stance'])
            for message in today['messages'][:2]:
                bubble(message,today['opponent_profile'])
            if st.button('対話の続きを読む', type='primary', width='stretch'):
                navigate('対話',today['id'])
        else:
            st.write('今日の対話はまだ準備されていません。')
            # Single fallback per user/day, never retriggered by a rerender after failure.
            key = 'avatar_initial_' + uid + '_' + day_jst()
            if not st.session_state.get(key):
                st.session_state[key] = True
                try:
                    with st.spinner('初回の対話を用意しています…'):
                        engine.generate(uid,'daily')
                    st.rerun()
                except Exception:
                    st.info('準備できませんでした。下のボタンから再試行できます。')
            if st.button('今日の対話を用意する',type='primary'):
                generate(engine,uid,'daily')
    plan = engine.growth_plan(uid)
    with st.container(border=True):
        st.subheader('AIを成長させる')
        st.caption('今回深掘りする価値観: ' + plan['value'])
        st.write(plan['title'])
        st.caption('AIが理解していること')
        st.write(plan['understood'])
        st.caption('まだ十分に理解していないこと')
        st.write(' / '.join(plan['unknowns']))
        if st.button('成長につながる対話を見る',width='stretch'):
            generate(engine,uid,'growth',plan['value'])
    left,right = st.columns(2)
    with left.container(border=True):
        st.subheader('自分の価値観')
        st.write('AIが理解した価値観を確認')
        if st.button('価値観を確認する',width='stretch'):
            navigate('価値観')
    with right.container(border=True):
        st.subheader('対話履歴')
        st.write('過去の会話と訂正を振り返る')
        if st.button('履歴を振り返る',width='stretch'):
            navigate('履歴')


def dialogue(engine, uid):
    cid = st.session_state.get('avatar_conversation')
    if not cid:
        st.info('ホームで対話を選んでください。')
        if st.button('別の対話を見る',type='primary'):
            generate(engine,uid,'extra')
        return
    conv = engine.store.conversation(uid,cid)
    if st.button('← 戻る'):
        navigate('ホーム')
    st.caption(LABELS[conv['conversation_mode']])
    if conv.get('target_value_type'):
        st.caption('成長対象: ' + conv['target_value_type'])
    st.title(conv['conversation_title'])
    if notice:=st.session_state.pop('avatar_saved_notice',None):
        st.success(notice)
    corrections = engine.store.corrections(uid,cid)
    with st.container(height=620,border=False):
        for message in conv['messages']:
            bubble(message,conv['opponent_profile'])
            if message['speaker']=='avatar' and st.button('発言を訂正',key=f'avatar_edit_{cid}_{message["turn_index"]}'):
                st.session_state.avatar_edit_turn=message['turn_index']
                st.session_state.avatar_edit_conversation=cid
                st.rerun()
            for row in corrections:
                if row['turn_index'] != message['turn_index']:
                    continue
                with st.expander('あなたの訂正 · ' + display_time(row['created_at']),expanded=True):
                    st.write(row['text'])
                    if row['reason']:
                        st.caption('理由: ' + row['reason'])
                    if row['status']=='done' and row['analysis']:
                        st.caption('AIが今回学んだこと（AIによる解釈）')
                        st.write(row['analysis']['summary'])
                        st.caption('関連する価値観: ' + ' / '.join(a['value'] for a in row['analysis']['assessments']))
                        for update in engine.store.updates(uid,row['id']):
                            before,after=update['before'] or {},update['after']
                            if before.get('score')!=after['score'] or before.get('learning')!=after['learning']:
                                st.caption(f'{update["value"]}: スコア {before.get("score","—")} → {after["score"]} / 学習度 {before.get("learning","—")} → {after["learning"]}%')
                    else:
                        st.caption('訂正は保存済みです。AI分析は処理待ち、または再試行待ちです。')
    correction_editor(engine,uid,conv)
    pending = [j for j in engine.store.jobs(uid) if j['kind'] in ('analysis','rag') and j['status']!='done']
    if pending and st.button('保存済み訂正の学習・記憶への反映を再試行'):
        try:
            result = engine.process_corrections(uid)
            st.session_state.avatar_saved_notice = f'後続処理: 成功 {result["done"]} 件、再試行待ち {result["failed"]} 件'
            st.rerun()
        except Exception:
            st.info('後続処理は再試行待ちです。訂正原文は保存されています。')
    left,right=st.columns(2)
    if left.button('価値観を見る',width='stretch'):
        navigate('価値観')
    if right.button('別の対話を見る',width='stretch'):
        generate(engine,uid,'extra')


def values(engine,uid):
    st.title('AIから見たあなたの価値観')
    st.write('価値観を選ぶと、AIの理解と未確認の部分を確認できます。')
    profiles = {p['value']:p for p in engine.store.profiles(uid)}
    st.caption('スコアはアプリ内の推定値です。標準化された心理尺度の得点ではありません。学習度は根拠の充実度です。')
    selected=st.session_state.get('avatar_value_chip') or st.session_state.get('avatar_selected_value',VALUES[0])
    clicked=ring(profiles=list(profiles.values()),values=list(VALUES),selected=selected,key='avatar_ring',default=None)
    if isinstance(clicked,dict) and clicked.get('value') in VALUES and clicked.get('event') != st.session_state.get('avatar_ring_last'):
        st.session_state.avatar_ring_last=clicked['event']
        st.session_state.avatar_selected_value=clicked['value']
        st.session_state.avatar_value_chip=clicked['value']
        selected=clicked['value']
    st.session_state.setdefault('avatar_value_chip',selected)
    selected=st.pills('価値観を選択',VALUES,selection_mode='single',key='avatar_value_chip',label_visibility='collapsed') or selected
    st.session_state.avatar_selected_value=selected
    profile=profiles.get(selected)
    if not profile:
        st.info('この価値観の保存済みプロファイルはまだありません。')
    else:
        with st.container(border=True):
            st.subheader(selected)
            a,b=st.columns(2)
            a.metric('価値観スコア',f'{profile["score"]:g}/100')
            b.metric('学習度',f'{profile["learning"]:g}%')
            descriptions=('自分で考え、選び、行動すること','新しさや挑戦を求めること','楽しみや喜びを大切にすること',
                          '目標に向かい、能力を発揮すること','影響力や資源を重視すること','安心や安定を大切にすること',
                          '周囲への配慮とルールを大切にすること','文化や慣習を尊重すること','身近な人の幸福を大切にすること','広い社会や自然の幸福を大切にすること')
            st.write(descriptions[VALUES.index(selected)])
            st.markdown('**AIはこう理解しています**')
            st.write(profile['interpretation'] or 'まだ根拠が不足しています。中立の初期仮説です。')
            st.markdown('**まだ知らないこと**')
            st.write(' / '.join(profile['unknowns']) or '具体的な状況、判断が変わる条件や例外')
            st.caption('根拠: ' + (', '.join(profile['evidence_ids']) or '本人の確定根拠なし'))
            for condition in profile['conditions'][-5:]:
                st.write(condition)
    if st.button('この価値観を深掘りする対話を見る',type='primary',width='stretch'):
        generate(engine,uid,'growth',selected)


def history(engine,uid):
    st.title('対話履歴')
    limit=st.session_state.get('avatar_history_limit',60)
    conversations=engine.store.conversations(uid,limit)
    corrections=engine.store.corrections(uid)
    if not conversations:
        st.info('保存された対話はまだありません。')
    for conv in conversations:
        rows=[r for r in corrections if r['conversation_id']==conv['id']]
        related=sorted({a['value'] for r in rows if r['analysis'] for a in r['analysis']['assessments']})
        with st.container(border=True):
            st.caption(display_time(conv['created_at']) + ' · ' + LABELS[conv['conversation_mode']] + f' · 訂正 {len(rows)}件')
            st.subheader(conv['conversation_title'])
            if conv.get('target_value_type'):
                st.caption('成長対象: ' + conv['target_value_type'])
            if related:
                st.caption('関連価値観: ' + ' / '.join(related))
            if st.button('対話と訂正を見る',key='avatar_history_'+conv['id']):
                navigate('対話',conv['id'])
    if len(conversations)==limit and st.button('以前の対話も表示する'):
        st.session_state.avatar_history_limit=limit+60
        st.rerun()


def render(uid):
    # Preserve drafts across Streamlit's widget cleanup and page switches.
    for key in list(st.session_state):
        if key.startswith('avatar_draft_') and key.endswith(('_text','_reason')) or key=='avatar_value_chip':
            st.session_state[key]=st.session_state[key]
    st.markdown('''<style>
    .stApp {background:#fff;color:#171717;} .block-container{max-width:900px;padding-top:2rem;padding-bottom:7rem;}
    .avatar-header{display:flex;justify-content:space-between;align-items:center;gap:1rem;margin:1rem 0 1.8rem;}
    .avatar-header strong{font-size:24px;letter-spacing:-.5px}.avatar-header span{font-size:13px;color:#73777c;white-space:nowrap;}
    [data-testid="stSidebarNav"]{display:none;} [data-testid="stVerticalBlockBorderWrapper"]{border-radius:20px;}
    button[kind="primary"]{background:#161616!important;border-color:#161616!important;color:white!important;}
    .avatar-bubble{max-width:83%;padding:14px 18px;border:1px solid #e7e8eb;border-radius:18px;margin:14px 0;white-space:pre-wrap;overflow-wrap:anywhere;}
    .avatar-bubble p{margin:6px 0 0;line-height:1.8;}.avatar-bubble small{color:#727781;}
    .avatar-bubble.mine{margin-left:auto;background:#edf4fc;border-color:#e1ebf7;}.avatar-bubble.other{background:#fafafa;}
    .st-key-avatar_bottom{position:fixed;bottom:0;left:50%;transform:translateX(-50%);width:min(900px,100%);z-index:999;background:rgba(255,255,255,.97);padding:14px 20px max(14px,env(safe-area-inset-bottom));border-top:1px solid #e7e7e7;}
    .st-key-avatar_bottom [data-testid="stHorizontalBlock"]{flex-wrap:nowrap!important;gap:4px;}
    .st-key-avatar_bottom [data-testid="stColumn"]{min-width:0!important;flex:1!important;}
    @media(max-width:640px){.block-container{padding-left:1rem;padding-right:1rem;}.avatar-bubble{max-width:92%;}}
    </style>''',unsafe_allow_html=True)
    st.markdown('<div class="avatar-header"><strong>My Avatar</strong><span>あなたの分身AI</span></div>',unsafe_allow_html=True)
    engine=AvatarEngine()
    page=st.session_state.get('avatar_page','ホーム')
    try:
        {'ホーム':home,'対話':dialogue,'価値観':values,'履歴':history}.get(page,home)(engine,uid)
    except Exception:
        st.error('データを読み込めませんでした。接続設定とMy Avatarの追加SQLの適用状況を管理者に確認してください。')
    with st.container(key='avatar_bottom'):
        for label,col in zip(('ホーム','対話','価値観','履歴'),st.columns(4)):
            if col.button(label,key='avatar_nav_'+label,width='stretch',type='primary' if page==label else 'secondary'):
                navigate(label)
