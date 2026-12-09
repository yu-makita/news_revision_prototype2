-- Additive only. Review and apply manually against the verified prototype2 DB.
BEGIN;
-- No environment-identity table is required. The operator selects the target DB.
CREATE TABLE IF NOT EXISTS app.avatar_conversations (
 user_id text NOT NULL REFERENCES app.participants(user_id),
 conversation_id uuid NOT NULL, mode text NOT NULL CHECK(mode IN ('daily','growth','extra')),
 daily_date date, target_value text CHECK(target_value IN ('自主性','刺激','快楽','達成','権力','安全','同調','伝統','博愛','普遍主義')), payload jsonb NOT NULL,
 persona_snapshot jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(user_id,conversation_id),
 CHECK(payload ? 'messages' AND jsonb_typeof(payload->'messages')='array' AND jsonb_array_length(payload->'messages')=6),
 CHECK((mode='growth')=(target_value IS NOT NULL)),
 CHECK((mode='daily')=(daily_date IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS avatar_daily_unique ON app.avatar_conversations(user_id,daily_date) WHERE mode='daily';
CREATE TABLE IF NOT EXISTS app.avatar_corrections (
 user_id text NOT NULL, correction_id uuid NOT NULL, conversation_id uuid NOT NULL,
 turn_index integer NOT NULL CHECK(turn_index IN (1,3,5)),
 text_content text NOT NULL CHECK(length(trim(text_content))>0), reason text NOT NULL DEFAULT '',
 created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(user_id,correction_id),
 FOREIGN KEY(user_id,conversation_id) REFERENCES app.avatar_conversations(user_id,conversation_id)
);
CREATE TABLE IF NOT EXISTS app.avatar_evidence (
 user_id text NOT NULL REFERENCES app.participants(user_id), source_id text NOT NULL,
 origin_id text NOT NULL, payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(user_id,source_id), UNIQUE(user_id,origin_id)
);
CREATE TABLE IF NOT EXISTS app.avatar_value_profiles (
 user_id text NOT NULL REFERENCES app.participants(user_id), value_type text NOT NULL,
 payload jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(user_id,value_type),
 CHECK(value_type IN ('自主性','刺激','快楽','達成','権力','安全','同調','伝統','博愛','普遍主義')),
 CHECK((payload->>'score')::numeric BETWEEN 0 AND 100),
 CHECK((payload->>'learning')::numeric BETWEEN 0 AND 100)
);
CREATE TABLE IF NOT EXISTS app.avatar_value_updates (
 user_id text NOT NULL, source_id text NOT NULL, value_type text NOT NULL,
 before_payload jsonb, after_payload jsonb NOT NULL, metadata jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(user_id,source_id,value_type),
 FOREIGN KEY(user_id,source_id) REFERENCES app.avatar_evidence(user_id,source_id),
 FOREIGN KEY(user_id,value_type) REFERENCES app.avatar_value_profiles(user_id,value_type)
);
CREATE TABLE IF NOT EXISTS private.avatar_jobs (
 user_id text NOT NULL REFERENCES app.participants(user_id), kind text NOT NULL CHECK(kind IN ('analysis','rag','daily','backfill')),
 request_key text NOT NULL, status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','running','failed','done')),
 attempts integer NOT NULL DEFAULT 0, error_code text, result jsonb,
 updated_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(user_id,kind,request_key)
);
CREATE INDEX IF NOT EXISTS avatar_history_idx ON app.avatar_conversations(user_id,created_at DESC);
CREATE INDEX IF NOT EXISTS avatar_correction_history_idx ON app.avatar_corrections(user_id,conversation_id);
CREATE INDEX IF NOT EXISTS avatar_jobs_status_idx ON private.avatar_jobs(status,updated_at);
DO $$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['avatar_conversations','avatar_corrections','avatar_evidence','avatar_value_profiles','avatar_value_updates'] LOOP
   EXECUTE format('ALTER TABLE app.%I ENABLE ROW LEVEL SECURITY', t);
   EXECUTE format('REVOKE ALL ON app.%I FROM PUBLIC, anon, authenticated', t);
 END LOOP;
END $$;
ALTER TABLE private.avatar_jobs ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON private.avatar_jobs FROM PUBLIC, anon, authenticated;
-- Trusted server DB role only, matching existing participant session ownership checks.
COMMIT;
