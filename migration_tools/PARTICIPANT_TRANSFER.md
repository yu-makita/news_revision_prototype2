# 全参加者の移行：全体検証・暗号化スナップショット対応

既存の`.local_transfer/source.toml`・`target.toml`をそのまま使用する。設定の作り直し・パスワード再入力・001〜013の再実行は不要。今回は実DB接続・SQL実行・データ移行・Git操作を実施していない。

## 実行するコマンド

prototype2直下で、通常モードから新旧DBのデータが更新されない時間に行う。

```powershell
# 全32表のスキーマを先に一括検査し、取得したデータを暗号化保存してdry-run
python -X utf8 -B -m migration_tools.participant_transfer --all-participants --save-snapshot

# dry-run成功・対象17人と件数の確認後、取得済みデータから実移行（旧DBは再取得しない）
python -X utf8 -B -m migration_tools.participant_transfer --all-participants --use-snapshot --apply --confirm-plan <今回表示されたplan_digest>

# 同じ取得時点のデータを基準に、新DBの保存内容を読み取り専用で照合
python -X utf8 -B -m migration_tools.participant_transfer --all-participants --use-snapshot --verify-only
```

取得後に型・制約などでdry-runが失敗した場合でも、snapshot_savedが表示されていればデータは保存済み。DB定義の補完後は次のコマンドで再検証できる。

```powershell
python -X utf8 -B -m migration_tools.participant_transfer --all-participants --use-snapshot
```

--use-snapshotは取得時点の固定データを明示的に使う。旧DBの最新状態・新規参加者・追加訂正は確認しない。作成日時とnot_checked_frozen_snapshotを毎回表示する。最新状態に取り直すときだけ--save-snapshotで再取得する。既存の--participant/--list-participants/--check-config/--check-trackingも維持。

## 判明した実装上の問題と修正

旧実装はcatalog(conn)の辞書全体を完全一致で比較し、列順・型名の表記・NULL制約等の差を全てsource_target_schema_mismatchにしていた。INSERTも列順に依存していた。新実装は名前で比較・INSERTし、列順・PK/FKの同義の順序・型の同義語（vector/ extensions.vectorの同義表記等）を正規化する。losslessな整数拡張・varcharからtext等も許可。狭い型への変更やタイムゾーンを失う変更は推測で通さない。

SQL001〜012はprototype1/prototype2のファイル上は同一定義。013は004の正式なspeech_style_profilesを補完するもの。実DBのどの差異で直近のエラーになったかは、まだ実DBメタデータを取得していないため未確定。今後は全対象の差を一度に表示し、最初の表だけで停止しない。定義が不一致なら長いデータ取得の前に停止する。移行先の既存データとの衝突も全表まとめて、この段階で確認する。

## 一括スキーマ監査

全32表について以下を取得する。

- 列名・型（vector次元含む）・NULL制約・生成/IDENTITY属性・既定値
- 主キー、外部キーの列対応・参照先・詳細定義（MATCH/更新削除動作等）
- CHECK式、UNIQUE/部分索引/NULLS NOT DISTINCT/有効状態を含むインデックス
- current_corrections/current_individual_values/current_common_values/pgvector_searchableの定義、列、security_invoker

schema_comparisonに全不足表・不足列・非互換型・主キー/FK不足をまとめて出力。NULL制約・追加任意列・CHECK/索引/ビュー定義の差は、データを検査して扱う。索引名や非UNIQUE索引の違いだけでは移行を止めない。ビューの列順差は結果を列名で比較する。security_invokerの弱体化は拒否。

基本カタログ取得は従来32表×3往復から、全表まとめて3往復へ変更。追加の既定値/CHECK/索引/ビュー/FK詳細も全表一括取得。実測時間は未測定なので速度改善率は提示しない。

## 不足SQLが必要な場合

固定の追加SQLを無条件に適用しない。不足が見つかった場合だけ、全表分を`.local_transfer/schema_repair.sql`の1ファイルにまとめて生成し、schema_repair_generatedを表示する。これは新DB専用・自動適用なし。

適用順：既に完了しているSQL001〜013の後に、今回生成されたschema_repair.sqlだけを新DBのSQL Editorで実行し、その後再dry-runする。古い実行時のファイルを無条件に使わず、今回生成されたことを確認する。

生成するのは必要なCREATE TABLE/ADD COLUMN、全PK・必要なUNIQUE索引を作ってからFK、CHECK・非UNIQUE索引、依存順のビュー補完。既存ビューの列順は維持して不足列を追加する。新表はRLSを有効化し、PUBLIC/anon/authenticatedから原本表への権限を外す。補完索引は名前の衝突を避ける。既存データのDELETEや破壊的な型変更・既存PKの削除は生成しない。非互換型や対象外のビュー列など、自動で安全に解決できない差は明示して止める。内容確認が必要であり、未知のDBドリフトを必ず自動修復できるとは保証しない。

## データ型と整合性の事前検証

新DBのREAD ONLYトランザクションで、全対象行をjsonb_populate_recordsetに通し、UUID・JSONB・timestamp・bytea・vector等のDB入力変換を検査する。全NOT NULL/CHECK、追加UNIQUE（式・部分索引・NULLS NOT DISTINCT含む）を評価し、失敗は表・件数・固定コード・SQLSTATEだけでまとめる。エラーの原文や行の内容は出力しない。

PK重複・PKのNULL・外部キー依存先・MATCH FULLの部分NULLも事前検証する。sourceにしかない列を捨てることはない。targetの追加任意列は既定値/NULLを使い、その結果もCHECK/UNIQUEで検証する。任意のCHECK式・default式の評価は必ずREAD ONLYなので、その事前検証中に書込みを許可しない。

実移行前にも検証し、新DBの対象表は空であることを要求する。SQL002のpgvector_backend未有効化singletonだけは初期値として許可し、実移行の同一トランザクション内で置き換える。experimentのusage_tracking等の初期値は移行対象外。既存データへのマージ・上書きはしない。

## 依存順・版管理・RAG

取得済みの親行をメモリ索引で再利用し、未取得の親キーだけ250件までまとめて照会する。FKの親→子、過去版→新しい版→headの順序を維持する。INSERTは列名指定・同じ表の連続行を最大250件単位で実行する。行ごとの往復をやめ、保存内容と件数は表単位で比較する。

実際の挿入は単一トランザクションと対象表ロックで行い、内容・全表件数・現在版・有効EmbeddingプロファイルのRAG検索可能集合が一致した場合だけコミットする。失敗は全ロールバック。RAGのprofile_id、設定、metadata、ベクトル、過去版、tombstone、current headをそのまま保持し、Embedding APIで再生成しない。

pgvector検索本体はuser_id/profile_idで絞るため、照合もその有効プロファイルに合わせる。任意の検索文のEmbedding生成や類似度検索APIの疎通はこのCLIの検証対象外。実データによるSQL型変換・実制約・ビュー結果はユーザーが実行するdry-run/実移行で初めて確認でき、今回Codexは実DBへ接続していない。

## 取得済みデータの保護と再利用

--save-snapshotは`.local_transfer/transfer_snapshot.dpapi`へWindows DPAPIで暗号化して保存する。平文JSONへのフォールバック、追加のパスワード入力はない。元と同じWindowsユーザーでのみ再利用可能。新旧project-ref、新DBの環境UUID、参加者範囲を照合し、別環境のキャッシュは拒否する。パスワードやDSNはキャッシュに含めない。暗号化失敗時は既存キャッシュを残す。

`.local_transfer/`全体は既存.gitignoreで除外済み。設定ファイル・証明書・補完SQL・暗号化データをGitHubへ手動/強制追加しない。Gitコマンドを使わない既存の追跡検査も維持する。DPAPI暗号化の往復は固定のテスト文字列でローカル確認済みだが、実参加者のデータ保存はしていない。

スナップショットはある時点の資料を再現する機能で、旧DBが後で変わっていないことの証明ではない。最新との差異も検査したい場合は--use-snapshotを付けず再取得して--verify-onlyする。この場合は旧DBの現在状態と比較するので、更新済みなら不一致になる。

## 対象と除外

対象はCLIのOWNER_TABLES/SHARED_TABLESに限定：参加者・基本プロフィール/Big Five/話し方、ニュース提示/選択/本人回答/訂正、訂正の原本/改訂/versions/heads、個別・共通価値観/評価/根拠、news sessions/heads/resolutions、RAG documents/memories/versions/heads、必要な原本行・記事・Embedding設定・有効化依存行。

実験評価原本/進行、待機ジョブ/リース、outbox/sync_receipts、不要な旧Pineconeアーカイブ本体、Authリンク/ログインコード/共有許可は除外。既に本人の通常学習へ取り込んだ実験由来の訂正と記憶は保持する。原本JSONの所有者も確認し、範囲外・不明・参照元と不一致の原本は止める。

pgvector_versions.source_batch/backend.active_batchと実RAGのJOINに必要なrag.pinecone_imports行は保持。全体manifest/reportは不要な個人情報を含み得るため削減し、元hashを由来として残して新JSONのhashを計算する。元バッチ全体のバックアップを再現するものではない。通常利用回数があるexperiment.completed_usage等は対象外なので、新旧の利用回数表示が同一になる保証はない。

## 未検証事項・失敗時

実DBの現在の全差異、実データの制約評価、実PostgreSQLでの型変換、実移行の成功はまだ未確認。実DBの追加トリガー・独自型・制約などがある場合は、今回のモックだけでは保証できない。互換性が分からない場合に黙って値を変換・削除して成功扱いにはしない。

コミット直後に接続切断した場合は成功通知だけ失われる可能性がある。再applyや削除をせず--use-snapshot --verify-onlyで確認する。新DBに移行済みデータがあればapplyは停止する。source.toml/target.tomlの作り直しやパスワード再入力は不要。
