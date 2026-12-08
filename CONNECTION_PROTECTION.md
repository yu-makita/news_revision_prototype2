# prototype2 接続保護

旧プロジェクトの設定をコピーしないでください。DBへ実接続する検証は未実施です。

1. 新Supabaseを別途用意し、SQL Editorでproject-refを確認する。
2. 新しい環境識別UUIDを自分で発行する。`migration_tools/000_prototype2_environment_identity.sql.example`の置換箇所を編集し、新DBだけへ手動適用する。今回は未適用。再実行時のINSERTは一意制約で失敗し、既存識別子を上書きしない。
3. ルート`.env`またはCloud Secretsに`.env.example`の項目を設定する。`PROJECT_NAME=news_revision_prototype2`、`PROJECT_CONFIG_SOURCE=local`（Cloud/Actionsはenvironment）、project-ref、環境UUID、PGHOSTの完全一致許可リストが必須。project-refは新プロジェクトの実値を使用する。
4. PGHOSTは`db.<project-ref>.supabase.co`またはSupabase Session poolerのホスト。poolerではPGUSERを`<role>.<project-ref>`にする。ポート5432、verify-full、CA証明書のファイルパスPGSSLROOTCERTを明示する。CloudではSecretsのSUPABASE_DB_CA_CERTにPEMを設定すれば、起動時に検証して専用の一時ディレクトリへ保存しPGSSLROOTCERTを設定する。明示パスの入力は不要。PEMがない場合は既存の明示パス方式を維持する。パスワードも個別設定する。
5. RAG_BACKEND=pgvector必須。DSN・passfile・libpqサービス設定は拒否する。migration_tools/.envは禁止。親.env探索は行わない。環境変数とルート.env/Secretsの競合も拒否する。端末に旧設定が残る場合は新環境専用プロセスで起動する。
6. DB接続直後に読み取り専用トランザクションで識別子を照合する。照合できない接続は閉じる。プール新規接続と貸出時も照合する。識別子テーブルへのアプリ更新経路はない。接続ロールに識別子の変更権限を与えない運用を推奨する。
7. バッチはDAILY_NEWS_BATCH_ENABLED=1、ワーカーはCORRECTION_WORKER_ENABLED=1をそれぞれ明示した時だけ有効。初期値0。dry-runも有効化が必要。既存の無効化済みActions定義は自動では復活しない。

CODE_COPY_MANIFEST.jsonは複製直後の基準であり、今回の編集後のハッシュとは異なる。旧DBの識別子は調査・設定していないため、旧project-refや認証情報をすべて手作業で新環境として登録した場合まで識別する仕組みではない。新DBの識別子を旧DBへ作らないこと。

検証は`python -B -m unittest discover -s tests -p test_connection_protection.py`。外部接続をモックし、他の既存統合テスト・アプリ・バッチ・ワーカーを起動しない。
