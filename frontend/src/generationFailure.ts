const messages:Record<string,string>={
  model_auth_failed:'AIサービスの認証設定を確認してください。',
  model_not_found:'指定モデルの利用可否を確認してください。',
  model_rate_limited:'AIサービスの利用上限に達しました。時間をおいて再試行してください。',
  model_unavailable:'AIサービスで一時的な障害が発生しています。',
  model_request_invalid:'AIへの要求が受け付けられませんでした。サーバーログを確認してください。',
  model_timeout:'AIの応答がタイムアウトしました。',
  model_output_limit:'AIの出力が上限で中断されました。',
  model_response_blocked:'AIの応答が正常に完了しませんでした。',
  model_empty_response:'AIから有効な応答が返りませんでした。',
  model_output_invalid:'AIの応答形式を確認できませんでした。',
  model_output_length:'AIの発言が文字数の制約を満たしませんでした。',
  news_ranking_incomplete:'ニュース候補の評価が不足しています。',
  memory_reference_invalid:'AIの記憶参照IDに不整合がありました。',
  news_reference_invalid:'AIのニュース参照IDに不整合がありました。',
  database_schema_missing:'必要なDBテーブル・列の適用状況を確認してください。',
  database_unavailable:'DBへ接続できませんでした。',database_busy:'DB処理が混雑または競合しています。',
  batch_disabled:'実行環境のバッチ有効化設定を確認してください。',configuration_invalid:'実行環境の設定を確認してください。',
  generation_busy:'別の生成処理が実行中です。',news_fetch_failed:'共通ニュースの取得に失敗しました。',
};
export function generationFailure(result:{error_code?:string;failed_slot?:number}|null){
  if(!result)return '';
  const prefix=[1,2,3].includes(result.failed_slot||0)?`${result.failed_slot}件目で停止しました。`:'';
  return prefix+(messages[result.error_code||'']||'詳細原因は記録されていません。サーバーログを確認してください。');
}
