-- prototype2新Supabase専用の不足テーブル補完。004と同一の正式定義。
-- 前提: appスキーマとapp.participants(user_idのPRIMARY KEY)が存在すること。
-- 既存テーブルがある場合は停止する。既存データ・定義を上書きしない。
-- 旧DBには適用しない。001〜012を再実行する必要はない。
-- Independent of legacy participant columns and correction/value/RAG records.
BEGIN;
CREATE TABLE app.speech_style_profiles (
    user_id text PRIMARY KEY REFERENCES app.participants(user_id),
    profile jsonb NOT NULL DEFAULT '{"version":1,"preset_id":"neutral"}'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (jsonb_typeof(profile) = 'object'),
    CHECK (profile ? 'version' AND profile->>'version' = '1'),
    CHECK (profile ? 'preset_id' AND profile->>'preset_id' IN
        ('neutral','polite','frank','crude','dialect','feminine'))
);
ALTER TABLE app.speech_style_profiles ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON app.speech_style_profiles FROM PUBLIC, anon, authenticated;
COMMENT ON TABLE app.speech_style_profiles IS
    'Explicit expression-only initial presets. Versioned profile permits future extensions; no automatic learning.';
COMMIT;
