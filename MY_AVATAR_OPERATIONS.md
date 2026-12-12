# My Avatar 適用・運用手順

React PWA の起動・API・05:00 JST の対象者指定生成は [PWA_OPERATIONS.md](PWA_OPERATIONS.md) を参照してください。以下は既存 Streamlit / CLI の手順です。

対象は `news_revision_prototype2` のみ。以下の本番操作は今回実行していません。
17人分の実データ、旧環境、prototype1には変更していません。commit・push・Cloudデプロイも未実施です。

## 1. 適用順

1. 新Supabaseのバックアップを取得し、現在の17人分の件数・関連表の件数を記録する。
2. prototype2のPGHOST・PGUSER・PGDATABASEを確認する。旧環境のDSNやSecretsを混ぜない。
3. `migration_tools/014_my_avatar.sql` と `015_avatar_pgvector_search.sql` をレビューし、新Supabaseだけに適用する。
4. 1ユーザーのbackfillをdry-run → 本人由来の原本を管理者が確認 → 明示適用 → verify。
5. 1ユーザーの日次生成と訂正・RAG反映を確認する。その後17人へ広げる。
6. Streamlit Cloudのmain fileを従来どおり `app.py` としてデプロイする。
7. Actionsを手動実行だけで有効にする。新DBへの保存を確認してから06:00 JSTのscheduleを有効にする。

新UIは通常ログイン後の既定画面です。**コードのCloud適用より先にSQLを適用してください。**
SQL未適用・接続不良の場合は一般的な案内を表示し、旧DBへフォールバックしません。

## 2. PowerShell: ローカル環境とテスト

Python 3.12が利用できるPowerShellで、prototype2のルートから実行します。

```powershell
Set-Location 'C:\Users\makit\Documents\作業用\プログラミング\news_revision_prototype2'
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p 'test_my_avatar*.py' -v
python -m unittest discover -s tests -v
python -m compileall -q my_avatar app.py tests/test_my_avatar.py tests/test_my_avatar_ui.py
git diff --check
```

全体テストには変更前から再現する35件の失敗があります。詳細は `MY_AVATAR_IMPLEMENTATION.md` 参照。
それを隠すために接続ガードを外さないでください。

今回の検証環境ではPythonがPATHになく、Codexの同梱Pythonを使用しました。検証用依存パッケージ、
合成画面、比較用コピー、ログ、画像はGit除外の `.local_transfer/` にあります。運用コードには不要です。

## 3. SQLの適用

`.env` またはCloud Secretsには既存の保護設定を維持します。

- `PROJECT_...` 設定は不要。DB環境識別表の作成・照合も不要。
- `PGHOST`、`PGPORT=5432`、`PGDATABASE`、`PGUSER`、`PGPASSWORD`
- `PGSSLMODE=verify-full`
- `PGSSLROOTCERT` または `SUPABASE_DB_CA_CERT`（既存のPEM一時ファイル化に対応）
- `RAG_BACKEND=pgvector`

SQLは追加型で、旧テーブルのDROP/TRUNCATE/UPDATEやデータ投入はありません。
6つの新テーブルにRLSを設定し、PUBLIC / anon / authenticatedのアクセスを取り消します。
既存と同じ信頼済みサーバーDBロールから、アプリの本人認証境界を通じて利用します。
ブラウザからのSupabase直接アクセスは追加していません。

次は**ユーザーがレビュー後に実行する、本番スキーマ変更コマンド**です。
TLS verify-fullとCAによるホスト名検証を通ります。Codexは実行していません。

```powershell
@'
from pathlib import Path
from connection_guard import load_project_environment
from runtime_settings import configure_certificate
from postgres_storage import connect_application
load_project_environment()
configure_certificate()
with connect_application() as conn:
    for name in ("014_my_avatar.sql", "015_avatar_pgvector_search.sql"):
        conn.execute((Path("migration_tools") / name).read_text(encoding="utf-8"), prepare=False)
print("My Avatar additive schema applied")
'@ | python -
```

適用後、既存の参加者・訂正・RAG件数が適用前と一致すること、新規表とインデックスが揃うことを確認します。

```sql
SELECT count(*) AS participants FROM app.participants;
SELECT count(*) AS original_corrections FROM app.correction_evidence;
SELECT count(*) AS original_values FROM app.individual_values;
SELECT n.nspname,c.relname,c.relrowsecurity
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE c.relname IN ('avatar_conversations','avatar_corrections','avatar_evidence',
                   'avatar_value_profiles','avatar_value_updates','avatar_jobs')
  AND n.nspname IN ('app','private') AND c.relkind='r';
SELECT indexname FROM pg_indexes
WHERE schemaname IN ('app','private') AND indexname LIKE 'avatar_%';
```

既存17人の実DBスキーマは今回接続して照合していません。事前にリポジトリの001〜013と現在の表・ビューが
一致していることも確認してください。14は既存の `app.participants` を前提とし、環境識別表は不要です。
`CREATE ... IF NOT EXISTS` は繰り返し適用用であり、同名・異構造の既存表を修復するものではありません。

## 4. 初期学習: 読取確認 → 1人 → 全員

以下の `P0001` は例です。管理者が確認した対象IDへ置き換えてください。

```powershell
# 読取のみ。LLM呼出・DB更新・Embedding生成はしない
python -m my_avatar.cli backfill --user P0001
python -m my_avatar.cli backfill

# 件数を確認してから明示適用。ローカル.envに同名設定がある場合は値を一致させる
$env:AVATAR_BACKFILL_ENABLED = '1'
python -m my_avatar.cli backfill --user P0001 --apply
python -m my_avatar.cli verify --user P0001

# 1人の検証完了後に実行
python -m my_avatar.cli backfill --apply
python -m my_avatar.cli backfill --apply --failed-only
python -m my_avatar.cli verify
```

通常時は `AVATAR_BACKFILL_ENABLED=0` に戻します。`.env`に設定している場合は同ファイルも合わせます。
相違する環境変数を上書きして接続保護を回避しないでください。

dry-runレポートは根拠の件数・処理予定数です。AI採点済みの仮スコアを作るモードではありません。
適用時に根拠ごとに構造化採点し、10価値をプログラムで再計算します。
成功した原本IDは再実行で追加学習されません。途中まで成功したユーザーも未処理分だけ再実行します。
ログには原文・氏名・回答内容を出さず、対象のハッシュと件数を出します。

## 5. 日次生成・訂正再試行

```powershell
# スキーマ・接続・対象日の既存結果を読むだけ
python -m my_avatar.cli daily --user P0001

# ローカル.envと環境変数が衝突しないよう、既存のサービス有効化設定を揃える
# DAILY_NEWS_BATCH_ENABLED=1 が必要
python -m my_avatar.cli daily --user P0001 --apply --fetch-news
python -m my_avatar.cli daily --apply --fetch-news
python -m my_avatar.cli daily --apply --failed-only
python -m my_avatar.cli daily --day 2026-12-09 --user P0001 --apply

# 訂正原文を保存済みのanalysis/ragジョブのみ再処理
python -m my_avatar.cli corrections --user P0001
# CORRECTION_WORKER_ENABLED=1 が必要
python -m my_avatar.cli corrections --user P0001 --apply
python -m my_avatar.cli corrections --apply --failed-only

python -m streamlit run app.py
```

日付はJST単位です。同日の成功済み対話は保存・LLM呼出をせず再取得します。
`--fetch-news` は共通ニュースを既存バッチで取得・保存してからユーザー処理へ進みます。
日次生成途中のユーザー失敗は他ユーザーを止めず、終了コードで失敗を通知します。
ジョブはユーザー単位のセッションadvisory lockで直列化され、プロセス終了でロックが解放されます。
`running` のまま中断したジョブも通常の再実行で回収できます。`--failed-only` は明確なfailedだけを対象にします。

訂正後はまず原文と2種類のジョブをCOMMITし、その後にAI分析とRAGを処理します。
UIの処理中に待ち時間は生じますが、外部API失敗で保存済み原文は戻りません。
UIの「保存済み訂正の学習・記憶への反映を再試行」かCLIで後続処理を再実行できます。
旧 `correction_worker.py` は新しいジョブを処理しません。新旧のジョブは別管理です。

## 6. Streamlit Cloud Secrets

上記接続保護設定と既存の認証設定を引き継ぎます。秘密値はファイルへコミットしません。

| 設定 | 内容 |
|---|---|
| `LLM_PROVIDER` | 現在利用する `gemini` または `groq` |
| `GEMINI_MODEL` / `GROQ_MODEL` | 現在の対応モデルを明示。構造化出力対応を実APIで確認する |
| `GEMINI_API_KEY` / `GROQ_API_KEY` | 対応する既存キー |
| `SUPABASE_DB_CA_CERT` | 新Supabase接続に使用するCA PEM。既存の一時ファイル化を再利用 |
| `RAG_BACKEND` | `pgvector` を維持 |
| `VALUE_SCHEMA_V2_ENABLED` | 既存の `1` を維持 |
| `RAG_WRITES_FROZEN` | 移行照合済みのpgvectorへ書込許可する運用段階でのみ `0` |
| `AVATAR_PRIOR_WEIGHT` | 任意。初期値 `5` |
| `AVATAR_QUANTITY_TARGET` | 任意。初期値 `8` |
| `AVATAR_DIVERSITY_TARGET` | 任意。初期値 `5` |
| `AVATAR_SIMILARITY` | 任意。初期値 `0.88` |
| `AVATAR_BACKFILL_ENABLED` | 通常は `0`。専用初期学習CLIを実行するときだけ `1` |

Embeddingモデルは既存の有効化済みRAGプロファイルを使います。新しいEmbeddingモデル名は追加していません。
ローカルOllamaクライアントの拡張は今回行っていません。My Avatarの構造化処理はGemini/Groqを対象とします。

## 7. GitHub Actions

準備済み: `.github/workflows.disabled/my_avatar.yml.disabled`。**現時点では一切起動しません。**
既存の日次ニュース・訂正同期ワークフローも無効のままです。

手動検証を開始する段階で、ユーザーが次を実行してレビュー・commit・pushしてください。

```powershell
New-Item -ItemType Directory -Force .github/workflows | Out-Null
Copy-Item .github/workflows.disabled/my_avatar.yml.disabled .github/workflows/my_avatar.yml
git diff --check
git status --short
```

必要なSecretsは既存名を使用します:
`PGHOST` / `PGDATABASE` / `PGUSER` / `PGPASSWORD` / `SUPABASE_DB_CA_CERT` /
`GEMINI_API_KEY` / `GROQ_API_KEY`。

Variables:
`LLM_PROVIDER` / `GEMINI_MODEL` / `GROQ_MODEL` /
`DAILY_NEWS_BATCH_ENABLED` / `CORRECTION_WORKER_ENABLED` / `RAG_WRITES_FROZEN`。
LLMのprovider・modelは既存Secret名のフォールバックもあります。新旧DBの値が混在していないことを確認します。

1. `command=verify, apply=false` で手動実行。
2. `command=daily, user=確認対象ID, apply=false` で保存済み状態を確認。
3. `DAILY_NEWS_BATCH_ENABLED=1` と対象PG接続先を確認し、`apply=true` で1人を生成。
4. 同日の再実行で結果が変わらないこと、保存先が新Supabaseであることを検証。
5. 全員の手動実行を確認してから、YAMLのコメント済み `schedule` を有効化する。

cronは `0 21 * * *`、06:00 JSTです。スケジュール実行では共通ニュース保存→全ユーザー生成を行います。
訂正の定期再試行も必要なら、まず `command=corrections` の手動実行を検証してください。
新ワークフローにbackfillの自動実行は含めていません。

## 8. 実環境の受入確認

- 既存17人の件数・認証・Big Five・旧訂正・個別価値観・RAG原本が適用前と同じ。
- 未認証画面・新規登録・登録完了・通常ログイン・プロフィール設定・ログアウトが利用可能。
- 今日の保存済み対話を何回表示してもLLM呼出がない。未生成時だけ初回補完する。
- 相手AI/分身AIの6発言が保存され、分身の3発言だけ訂正できる。
- 複数発言を訂正し、原文・理由・学習結果・更新前後の値が履歴で確認できる。
- RAG停止時も原文が残り、再試行で反映される。分析済みの訂正を二重学習しない。
- 価値観円環・チップと詳細が保存済み値を表示し、成長対象以外の価値観も更新される。
- 別ユーザーで前ユーザーの下書き・会話・記憶が見えない。
- 新しい対話の人物像スナップショットに最新の本人訂正と更新済みプロファイルが含まれる。
- PC・実スマートフォン・Cloud上のコンポーネント表示を確認する。

以上は実Supabase・実LLM・Cloudでは未実施です。ローカル合成DBとモックによる検証と区別してください。

## 9. My Avatar訂正のpgvector保存・次回参照（2026-12-09修正）

`RAG_WRITES_FROZEN=0` により書込凍結は解除されます。その設定値を今回変更していません。
ただし従来の002で定義された検索ビューは旧研究用訂正の原本・版だけを認めるため、
旧My Avatarの保存形式では「ベクトル保存済みなのに検索されない」問題がありました。

`015_avatar_pgvector_search.sql` で検索ビューを拡張します。
ユーザー、訂正ID、対話ID、記憶ID、分身の発言であること、訂正原文＋理由の完全一致をDBで検証し、
本人が保存したMy Avatar訂正を検索可能にします。旧研究の現在版・確認状態の条件は維持します。
My Avatarは新しい記憶種別 `avatar_correction` と出典メタデータを保存します。
すでに旧形式 `correction` で保存成功したMy Avatar記憶も、実原本と一致すれば015適用後に検索対象となります。
再Embeddingや既存ベクトル・訂正原文の書換は必要ありません。

014適用済みの場合、**次の015だけをユーザーがレビュー後に適用**します。Codexは本番には実行していません。
002のpgvectorスキーマと014のMy Avatarスキーマが前提です。

```powershell
@'
from pathlib import Path
from connection_guard import load_project_environment
from runtime_settings import configure_certificate
from postgres_storage import connect_application
load_project_environment()
configure_certificate()
with connect_application() as conn:
    conn.execute(Path("migration_tools/015_avatar_pgvector_search.sql").read_text(encoding="utf-8"), prepare=False)
print("My Avatar pgvector search view updated")
'@ | python -
```

015は `CREATE OR REPLACE VIEW` と権限制限のみです。既存データ、版、現在版ポインター、ジョブのUPDATE/DELETEはありません。
適用前のアプリでも旧形式の保存を維持できます。通常のビュー変更ロックがあるため、運用時に適用してください。

凍結中に失敗したRAGジョブは、設定を0にしただけで自動的にdoneにはなりません。
対話画面の「保存済み訂正の学習・記憶への反映を再試行」を押すか、次を実行します。
対象IDは実際の本人IDに置き換えます。

```powershell
# 読取だけで未完了件数を確認
python -m my_avatar.cli corrections --user P0001 --dry-run
# CLIで再処理するときは、既存のCORRECTION_WORKER_ENABLED=1も必要
python -m my_avatar.cli corrections --user P0001 --apply
```

UIからの訂正保存・再試行にはworkerフラグは不要です。CLIにのみ既存の運用フラグを維持します。
Actionsを使う場合は、ローカル/Cloudとは別のActions Variablesも使用されます。
`RAG_BACKEND=pgvector`、有効化・照合済みの1024次元Embeddingプロファイル、Embedding用APIキーは必要です。
これらの不整合の拒否と、本人認証・評価中の読取専用制限・TLS/CAは維持します。

保存・検索の状態は、例えば次の読取SQLで確認できます。本文は表示しません。

```sql
SELECT c.correction_id, j.status AS rag_job_status,
 EXISTS (
   SELECT 1 FROM rag.pgvector_memories m JOIN rag.pgvector_heads h USING(user_id,memory_key)
   JOIN rag.pgvector_versions v ON v.user_id=h.user_id AND v.memory_key=h.memory_key
    AND v.version_id=h.current_version_id
   WHERE m.user_id=c.user_id AND m.memory_id='avatar:' || c.correction_id::text
    AND NOT v.tombstoned
 ) AS vector_saved,
 EXISTS (
   SELECT 1 FROM rag.pgvector_searchable v
   WHERE v.user_id=c.user_id AND v.memory_id='avatar:' || c.correction_id::text
 ) AS search_eligible
FROM app.avatar_corrections c
LEFT JOIN private.avatar_jobs j ON j.user_id=c.user_id AND j.kind='rag'
 AND j.request_key=c.correction_id::text
WHERE c.user_id='P0001'
ORDER BY c.created_at DESC LIMIT 10;
```

次の**新規生成**では、話題に関連する本人の記憶を検索し、原文と理由を人物像へ入れます。
出典IDは構造化出力の候補へ渡し、実際の発言参照IDも検証します。
すべての訂正を毎回引用する保証はなく、話題と検索順位に依存します。
訂正原文の重複学習を除外しても、検索結果の有効な別原本IDは参照可能にしました。

保存済みの「今日のイチオシ」は不変なので、同日の再表示だけでは再生成しません。
「別の対話」「成長対話」や翌日分の新規生成で確認してください。
人物像の `rag_status`、生成メタデータの `retrieved_memory_count`、各発言の参照IDで追跡できます。

モック/UIテスト51件と、実pgvectorを用いた合成DBテスト15件で確認しました。
実際の`.env`やAPIキーをテストへ取り込まない再実行方法は次のとおりです。

```powershell
python tests/run_isolated.py -p 'test_my_avatar*.py' -v
python tests/run_isolated.py
```

全体テストには従来から残るfixtureの失敗があります。隔離せず実設定と混ぜた実行結果とは区別してください。
実Supabaseと実Embedding APIでの動作確認は未実施です。
