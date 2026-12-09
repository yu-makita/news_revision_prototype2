# prototype2 接続設定（通常PG設定へ簡略化）

旧プロジェクトの設定をコピーしないでください。DBへ実接続する検証は未実施です。

1. 新Supabaseを別途用意し、SQL Editorでproject-refを確認する。
2. 環境識別UUIDや識別表の作成は不要。既存の識別表を削除・変更する処理もない。
3. ルート`.env`またはCloud SecretsにPGHOST、PGPORT、PGDATABASE、PGUSER、PGPASSWORDとCAを設定する。PROJECT_NAME / PROJECT_CONFIG_SOURCE / PROJECT_SUPABASE_REF / PROJECT_ENVIRONMENT_ID / PROJECT_ALLOWED_DB_HOSTSは不要。旧値が残っていても通常接続の検証には使わない。
4. PGHOSTは通常の単一ホスト名またはIPアドレスを指定する。PGPORTは有効なポート番号（省略時5432）、PGSSLMODEはverify-full（省略時も強制）。CA証明書のファイルパスPGSSLROOTCERTを指定するか、SUPABASE_DB_CA_CERTにPEMを設定する。PEMは既存の方式で検証・一時ファイル化する。PEMがなければ従来の明示パス方式を維持する。My Avatarには直接接続またはセッションを維持するpoolerを使う。
5. RAG_BACKEND=pgvectorはアプリのRAG設定として維持する。通常のDB接続自体はRAG設定に依存しない。DSN・passfile・libpqサービス設定は拒否する。migration_tools/.envは禁止。親.env探索は行わず、環境変数とルート.env/SecretsのPG設定競合は拒否する。廃止したPROJECT設定の競合は接続を止めない。
6. 接続作成前にverify-fullとCAの指定を検証し、libpqがCAチェーンとホスト名を検証する。実接続後・プール貸出時はTLSが有効でidleであることを確認する。環境識別表へのSQLは実行しない。旧validate_projectは通常PG設定の検証、旧verify_environmentはTLS確認の互換名として残す。
7. バッチはDAILY_NEWS_BATCH_ENABLED=1、ワーカーはCORRECTION_WORKER_ENABLED=1をそれぞれ明示した時だけ有効。初期値0。dry-runも有効化が必要。既存の無効化済みActions定義は自動では復活しない。

CODE_COPY_MANIFEST.jsonは複製直後の基準であり、編集後のハッシュとは異なる。アプリ独自のSupabase project-ref照合は廃止し、管理者が指定したPG接続先を使用する。旧DBからの専用移行では移行元の読取専用ロールとTLS、移行先との区別を維持する。移行先のPROJECT設定がない場合は通常PG設定から計画・スナップショット用の結び付けを作る。本番SQL・バックフィル・commit・pushは今回実施しない。

検証は`python -B -m unittest discover -s tests -p test_connection_protection.py`。外部接続をモックし、他の既存統合テスト・アプリ・バッチ・ワーカーを起動しない。

## 接続設定の簡略化後の検証（2026-12-09）

- 関連テスト152件: 全件成功。接続、CA、プール、通常PG設定だけでのアプリ/CLI、My Avatar、移行先設定を含む。
- 環境識別表を作らない合成17ユーザーのローカルDBテスト9件: 全件成功。
- 全体535件: 成功512、failure 1、error 22。残る23件の名前は変更前の失敗一覧の部分集合で、新規失敗なし。既存12件を解消。
- 構文確認とgit diff --check成功。

残る既存失敗は、PG設定のない起動fixture、バッチ/ワーカーのサービス有効化を省略したfixture等。
実DB・Cloudでの接続確認は未実施。本番SQL、バックフィル、commit、pushは行っていない。
SQL014を適用済みなら、この接続変更のための再適用や既存識別表の削除は不要。
