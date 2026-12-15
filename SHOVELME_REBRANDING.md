# ShovelMe（しゃべルミー）への名称変更と公開切り替え

## 今回の変更

- Reactヘッダー・起動中表示、HTMLのタブ名・application-name・Appleホーム画面名、PWAのname/short_nameをShovelMeへ統一。
- 日本語紹介文：しゃべルミー：分身AIとの対話で、あなたらしさを掘り起こす。
- 管理画面の利用件数・履歴種別は表示だけ変更。フィルターの送信値は既存のMy Avatar種別を維持。
- Streamlitのタイトル・ヘッダー・接続エラー案内、APIの表示タイトル、CLIの案内も変更。
- キャラクター名はルミー（LUMI）。今回は画像・キャラクター・インタビュー機能は追加していない。
- public/icon.svg、icon-192.png、icon-512.pngは人物シルエットと小さな丸で、旧名称の文字なし。画像変更・追加素材は不要。

変更ファイル：frontend/src/brand.ts、App.tsx、AdminConsole.tsx、brand.test.tsx、frontend/index.html、vite.config.ts、scripts/check-build.mjs、e2e/integrated.mjs、e2e/rebranding.mjs、app.py、my_avatar/ui.py、api.py、cli.py、tests/test_shovelme_branding.py、tests/test_avatar_conversation_quality.py、本書、PWA_OPERATIONS.md。

## 意図的に維持する内部名称

my_avatarパッケージ、APIルート、app.avatar_*テーブル、RAG識別子、avatar_session Cookie、CSRF生成キー、フロントエンドの保存キー・更新イベント、frontend/package.jsonの技術的パッケージ名my-avatar-pwaは変更しない。
研究履歴のMy Avatar対話・My Avatar訂正などは既存APIの識別値・検索条件なので維持し、React表示で変換する。本人が書いた原文・保存原本・CSVの原本値は改変しない。
既存の生成プロンプト中の技術名称、過去の設計・検証記録、GitHub Actionsのファイル名・name・concurrencyは維持する。モデル・thinking・学習・RAG・定期処理は変更しない。

## 現在の接続・公開構成の調査

Reactは/apiへの相対URLを利用する。HTML、Manifest、アイコン、Service Workerも同一originの相対URL。旧公開URLを固定した実行用コードは見つからず、ドメイン変更用の新規環境変数は不要。
APIはAVATAR_PUBLIC_ORIGINと書き込み要求のOriginが完全一致することを要求する。CORSミドルウェアで別originを許可する構成ではない。CSPもconnect-src 'self'。フロントとAPIを同じ公開URLで提供する方式を維持する。
認証CookieはHttpOnly、Secure（本番）、SameSite=strict、Path=/api、Domain指定なし。新ホストへCookieは移行しない。参加者ID・DBの人物データはそのままで、新URLでは再ログインが必要。
この調査ではRender管理画面、実環境の設定値、リポジトリ連携状態、希望サブドメインの空き状況を確認・変更していない。

## 利用者自身が行う切り替え手順

1. 現在のRenderサービスID、接続リポジトリ、mainブランチ、Build/Start Command、公開URLを控える。変更中にmainへのpushで自動デプロイされるため、公開反映のタイミングを先に決める。必要なら自動デプロイを一時停止する（今回Codexは変更していない）。
2. GitHubの対象リポジトリ → Settings → General → Repository nameをshovelmeに変更する。新規リポジトリを作る必要はない。名前が利用可能かは保存時に確認する。
3. ローカルで次のコマンドを実行する。今回Codexはremoteを変更していない。

```powershell
git remote set-url origin https://github.com/yu-makita/shovelme.git
git remote -v
```

4. Renderの既存Web Service → Settingsで連携先がyu-makita/shovelme、Branchがmainであることを確認する。自動追従していなければRepositoryの編集で同じ改名後リポジトリを選ぶ。GitHub Appがリポジトリを認識しない場合はRenderのGitプロバイダー連携とGitHub Appのアクセス許可を確認する。Build/Start Command、環境変数、サービスIDは維持する。
5. 既存サービスのSettingsでサービス名をshovelmeへ変更する。サービス名の変更と希望URLの取得を同一視せず、保存前後の警告・サービス上部の実URLを確認する。Renderの公式資料は名前を含む一意なonrender.com URLを説明しているが、既存サービスを改名した際のURL変更可否・自動変更・旧URL転送の保証までは確認できていない。https://shovelme.onrender.comがそのまま使えるかは管理画面での確認が必要。希望URLにならなければ、現在のURLを維持するか、Renderサポートへ確認する。既存サービスを削除して名前を空ける操作は行わない。
6. 実際の新公開URLが確定したら、同じサービスのEnvironmentでAVATAR_PUBLIC_ORIGINをそのHTTPS originへ更新する。パスや末尾の/を付けない。環境グループで共有している場合は、他サービスへ影響させない設定場所を確認する。
7. 内容を確認した後、利用者自身の判断でソースを公開反映する。今回の作業ではcommit・push・デプロイしていない。環境変数の保存で再起動・再デプロイが発生する可能性があるため、URL切り替えと同じ保守時間帯に行う。
8. 新URLでヘッダー、タブ、Manifest、ログイン、新規登録、ニュース、対話・訂正・学習、管理者権限を確認する。不要な実ユーザー対話の大量生成は行わない。
9. 問題がなければ新URLを利用者へ案内し、ブックマークとホーム画面の更新・再追加を依頼する。旧URLが新URLへ転送されるとは想定しない。転送の要否はRender側で別途確認する。

GitHubは旧リポジトリURLのWeb/Git操作を転送するが、ローカルremoteの更新を推奨している。旧リポジトリ名を別リポジトリで再利用すると転送が止まる。また、改名したリポジトリ内のActionをuses: owner/repo@refで呼ぶ場合は追従が必要。現在のワークフローはactions/checkout、actions/setup-pythonとローカルPythonモジュールを使い、このリポジトリの旧名をusesへ固定していない。
Secrets/Variablesの名前は変更不要。同じリポジトリのSettings → Secrets and variablesで保持を確認し、組織側で選択リポジトリ制限がある場合は権限も確認する。Render Deploy Hook等を別途保存している場合は値の有効性を管理画面で確認する（秘密値は出力しない）。既存scheduleの有効状態は今回変更しておらず、運用者がActions画面で確認する。

## 環境変数

| 項目 | 対応 |
| --- | --- |
| AVATAR_PUBLIC_ORIGIN | URLが変わる場合のみ、確定した新originに更新。希望URLならhttps://shovelme.onrender.com |
| AVATAR_API_ENV | 本番productionを維持 |
| AVATAR_COOKIE_SECURE | 本番1を維持 |
| AVATAR_API_DEMO | 本番0を維持 |
| AVATAR_LOGIN_MODE、ADMIN_ACCESS_CODE等 | 既存認証設定を維持。名称変更不要 |
| AVATAR_API_PROXY | ローカルVite用。開発APIの場所が変わらなければ変更不要 |
| PG*、SUPABASE*、GEMINI*、GROQ*、RAG* | 今回は変更不要・非変更 |

新URLをフロントエンドへビルド時注入しない。APIキー・DB管理資格情報をブラウザへ渡さない。

## PWA・旧インストール

同じURLで名称だけ変更する場合、既存のService Worker更新確認とManifest更新に従う。start_urlとscope、Manifestの暗黙の識別を変更していない。アプリ内の更新案内で再読み込みする。ホーム画面名の反映時期はOS・ブラウザ依存で、旧名が残れば再追加を案内する。
URLのホストが変わる場合は別originになるため、旧PWAのService Worker・Cookie・localStorage・参加者ID入力候補は新originへ移らない。新URLで再ログインし、PWAを再インストールする。サーバーの保存済み対話・学習結果は同じDBを使う限り維持される。旧PWAにキャッシュされた画面が見えても、旧URLのAPIが引き続き使える保証はない。
APIは従来どおりNetworkOnly、静的画面だけをprecacheする。新旧originをまたぐセッション共有やCSRF緩和は追加していない。

## 公式資料（2026-12-15確認）

- GitHubの改名・転送・remote変更：[Renaming a repository](https://docs.github.com/en/repositories/creating-and-managing-repositories/renaming-a-repository)
- Renderサービスの名前・公開URL：[Web Services](https://render.com/docs/web-services)
- Renderのリポジトリ変更場所：[Backing repo settings](https://render.com/changelog/change-your-services-backing-repo-or-image-in-the-render-dashboard)
- RenderのGit連携：[Connect your Git Provider](https://render.com/docs/git-provider)
- PWAの識別とorigin：[MDN Manifest id](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/id)

## 検証結果

- React/TypeScript/Viteの本番ビルド成功。Manifest、Service Worker、インストール名・Appleホーム画面名・秘密情報マーカーのビルド検証成功。
- React/Vitest：66件成功。
- Python全体：737件成功（失敗0、エラー0）。新しいHTTPS originでの認証、既存Cookie・CSRFの維持、旧origin拒否も合成データで検証。
- Chromeブラウザ：80項目成功（名称・PWA 18、新規登録・ID回復27、ニュース・管理18、延長後の訂正・会話更新・履歴保護17）。PC・スマホ幅を確認。LLMは合成固定応答、保存はメモリのみ。
- 初回の全体試験で旧テスト応答のconcrete_termsが現行の成長対話Schemaと一致しない4エラーを検出。tests/test_avatar_conversation_quality.pyの応答と旧プロンプト文言の検証だけを現行契約へ合わせ、12件の関連試験と全体再実行の両方で成功。生成・学習ロジックは変更していない。
- git diff --check成功。SQL追加・実DB操作・環境変数変更・Git remote変更・commit・push・Render設定変更・デプロイはなし。

実環境での名称変更、希望URLの確保、実機PWA更新確認は運用者による残作業。Dockerコンテナのビルドと実Gemini生成は今回の検証に含めない。
