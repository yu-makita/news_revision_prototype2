# prototype2 コード複製準備

## 現在の状態

この文書とスクリプト・設定例を作成しただけで、コピー先の作成やスクリプト実行は行っていません。
既存ファイル・DB・Pinecone・外部API・Git・環境設定は変更しません。
複製後も起動可能・接続安全確認済みという意味ではありません。下記の接続保護が未実装の間は、コピー先のapp.py、バッチ、ワーカー、診断CLIを実行しないでください。

## 実行方法（将来、実行を許可した時点でのみ）

Python 3.12以上の標準ライブラリだけを使用します。コピー元の仮想環境やアプリモジュールはimportしません。
コピー元のプロジェクト直下から次を実行します。今回はこれらも実行していません。

```powershell
# 計画表示のみ。DB接続・コピー先作成はしない。
py -3.12 -B clone_preparation/clone_to_prototype2.py

# 計画を確認後、実コピー。既存のコピー先には絶対に上書きしない。
py -3.12 -B clone_preparation/clone_to_prototype2.py --apply
```

既定のコピー先はコピー元と同じ親フォルダのnews_revision_prototype2です。
`--source`と`--destination`でパスを指定できますが、元名と先名・同じ親フォルダという制限は外せません。
空でもコピー先が既にある場合は停止します。`--force`や削除・上書き機能はありません。
実行中はコピー元とコピー先を編集しないでください。同時に第三者が経路を差し替える環境は対象外です。
コピー途中のエラーでは新規コピー先を残します。自動削除しません。CODE_COPY_COMPLETEがない先は未完了です。
再実行しても既存先には停止するため、残った内容の整理は人が別途確認してください。

## コピー対象

- スクリプトのROOT_FILESに列挙したアプリ用ルートPythonモジュール、CLI、必要文書。
- pages/、llm/、tests/のPythonコード。
- migration_tools/のPython・SQL・MJS。旧実験を含む既存テストとSQL001〜012も保持。
- requirements.txt、移行用requirements、.python-version、.gitignore、.streamlit/config.toml。
- 隔離DBテスト用package.jsonとpackage-lock.json。node_modulesはコピーしない。
- .github/workflows/*.yml・*.yamlは `.github/workflows.disabled/<元ファイル名>.disabled` に保管。
  `.github/workflows/`には有効な定義を作らないため、新リポジトリへ配置してもこれらは自動実行されない。
- 新規生成：.env.example、.streamlit/secrets.example.toml、migration_tools/connection.env.example、
  COPY_PREPARATION_GUIDE.md、CODE_COPY_MANIFEST.json、CODE_COPY_COMPLETE。

許可リスト以外を新たに見つけても、自動でコピー範囲を広げません。必要なファイルは個別レビュー後に追加してください。

## 除外対象

.git、venv/.venv、.env類、migration_tools/.env、実Secrets、秘密鍵、認証JSON、.pgpass、
.local_credentials、local_backups、ログ、キャッシュ、node_modules、個人別audit/result/plan、
その他JSON・CSV・SQLダンプ等のデータはコピーしません。
SQLはmigration_tools配下のマイグレーションコードだけを対象にし、バックアップディレクトリは対象外です。
main.py、test_predict.py、test_pinecone_memory.py、view_pinecone.py、旧バックアップ版モジュールなどの
外部接続確認用・旧経路スクリプト、.devcontainerの自動起動設定は既定対象外です。
アプリが使うpinecone_client.pyは互換性のため保持しますが、接続してよいという意味ではありません。
リンク・junction・hard link・通常ファイルでない対象は拒否します。

## 内容チェックの限界

許可ファイル内もUTF-8・サイズ・NUL・代表的なAPIキー形式・秘密鍵・JWT・認証付きDB URL等を確認し、疑いがあれば内容を表示せず停止します。
これは任意の個人情報やすべての秘密形式を検出する保証ではありません。コード・テスト・文書に手動で埋め込んだ実データは、人によるレビューも必要です。
検出がテスト用の偽データであっても自動で無視しません。既存研究コードを変更して回避せず、対象と根拠を個別確認してください。
コピー内容はハッシュで照合し、許可ファイルの相対パスとハッシュだけをマニフェストに残します。
元の絶対パス、秘密値、除外した個人別ファイル名の一覧は保存しません。

## 新環境の接続保護設計（提案・未実装）

設定例を作るだけでは保護は成立しません。現行コードはプロセス環境変数とmigration_tools/.envも参照し、
LLMにはload_dotenvの探索もあります。古い環境変数が残ると、フォルダ名が違っていても旧DBへ接続できます。
現行APP_ENV=publicの検証やRAG_WRITES_FROZENだけに依存しないでください。後者はDB原本保存まで止めません。
PROJECT_NAMEやPROJECT_SUPABASE_REFは、現行コードが自動で検証する設定ではありません。

新側で将来実装する保護は以下です。

1. Web起動・日次バッチ・同期ワーカー・管理CLIの共通入口で、アプリやSDKの初期化より前に検証する。
2. 新プロジェクトルートの明示的な設定ファイル、または新Cloud/Actions専用の設定だけを許可する。
   親ディレクトリの.env探索と旧migration_tools/.envへのフォールバックを禁止し、曖昧な継承環境変数は拒否する。
3. PROJECT_NAME、PROJECT_SUPABASE_REFと、新側で人が確認した接続先の許可リストを要求する。
   旧プロジェクトの識別情報と比較して同一先を拒否する。DB接続前にホスト・ユーザーのproject-ref・ポートを照合する。
   旧DBの値をコードや公開テンプレートへ埋め込まない。必要な照合情報は安全な設定で保持する。
4. この設計ではSUPABASE_DB_DSN、PGPASSFILE、複数ホスト・起動options等を拒否し、明示した個別PG設定だけを許可する。
   必須値が空・未設定・例示値なら接続しない。TLS verify-fullと新環境の証明書を要求する。
5. 新側専用のDB権限を使い、旧DBの資格情報を渡さない。接続後も新DBにだけ配置した環境識別子をREAD ONLYで確認し、一致前の書き込みを禁止する。
6. RAG_BACKEND=pgvector以外を拒否し、Pineconeへのフォールバックを無効にする。
   APIキー・モデルは新側専用に明示し、デバッグ出力に設定値を出さない。
7. Web・バッチ・ワーカーを同じ検証でテストする。設定なし、旧環境変数混入、旧project-ref、旧DSN、誤った接続先で、SDK/DBのconnect前に停止することを確認する。

今回はこの保護の実装も、新しいDB識別子の作成も行いません。保護実装・レビューが終わるまで起動しないことが準備段階の運用上の制約です。
新リポジトリではActionsを無効にしたまま準備し、保管された定義は新側Secrets/Variablesの確認後にだけ手動で有効化してください。
日次バッチと同期ワーカーではLLM設定の参照方法が異なるため、プロバイダ・モデルも個別に確認してください。

## 複製後の確認順序

1. CODE_COPY_COMPLETEとCODE_COPY_MANIFEST.jsonを確認し、必要なコード・テスト・全マイグレーションが揃っていることを確認する。
2. .git、.env、実Secrets、認証JSON、個人データ、バックアップ、ログ、キャッシュがないことを確認する。
3. .github/workflows/に有効なYAMLがなく、保管先の定義だけが存在することを確認する。
4. 上記の接続保護を新側に実装・静的検証する。旧プロジェクトとDBは変更しない。
5. 新しい仮想環境を作りrequirements.txtを使う。元のvenvは再利用しない。
6. 新側専用のDB/API設定を人が入力する。生成された例には秘密値・旧接続先は入っていない。
7. 接続を禁止したモックテストから確認し、新側の検証DBだけで統合検証する。
   Gitによるバックアップ保護検証を使う既存テストは、.gitをコピーしない直後のフォルダでは前提を満たさない可能性がある。
   また、local_backupsの実データfixtureは除外しているため、隔離DBテスト用の合成fixtureは別途準備が必要。
8. 空DBからのRAG有効化、実験用SQL適用、データ複製は別作業として計画する。コード複製スクリプトは行わない。
9. 新環境の独立性を確認してから、公開・ワークフロー有効化を個別に実施する。

この準備ではGit操作・DB接続・外部API接続・パッケージ導入・アプリ起動を行いません。
