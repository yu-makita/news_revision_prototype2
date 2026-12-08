# 旧対話入力は廃止。接続設定や環境変数を削除しない。
Write-Host '移行設定はローカルファイル方式へ変更しました。'
Write-Host 'python -B -m migration_tools.participant_transfer --init-config'
Write-Host '設定ファイル編集後: python -B -m migration_tools.participant_transfer --check-config'
