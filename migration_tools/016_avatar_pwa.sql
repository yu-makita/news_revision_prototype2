-- Additive PWA/API support. Review and apply manually after 014 and 015.
BEGIN;
ALTER TABLE app.avatar_conversations ADD COLUMN IF NOT EXISTS generation_key text;
CREATE UNIQUE INDEX IF NOT EXISTS avatar_generation_key_unique
 ON app.avatar_conversations(user_id,generation_key) WHERE generation_key IS NOT NULL;
CREATE TABLE IF NOT EXISTS private.avatar_api_sessions (
 token_hash text PRIMARY KEY, user_id text REFERENCES app.participants(user_id),
 is_admin boolean NOT NULL DEFAULT false, expires_at timestamptz NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), CHECK(user_id IS NOT NULL OR is_admin)
);
CREATE INDEX IF NOT EXISTS avatar_api_session_expiry ON private.avatar_api_sessions(expires_at);
CREATE TABLE IF NOT EXISTS private.avatar_api_login_attempts (
 bucket_key text PRIMARY KEY, started_at timestamptz NOT NULL DEFAULT now(), attempts integer NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS private.avatar_daily_targets (
 user_id text PRIMARY KEY REFERENCES app.participants(user_id), enabled boolean NOT NULL DEFAULT false,
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS private.avatar_generation_requests (
 request_id uuid PRIMARY KEY, user_id text NOT NULL REFERENCES app.participants(user_id),
 target_day date NOT NULL, kind text NOT NULL CHECK(kind IN ('daily','extra')),
 status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','running','done','failed')),
 requested_by text NOT NULL, result jsonb, attempts integer NOT NULL DEFAULT 0,
 lease_token uuid, lease_until timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS avatar_generation_pending ON private.avatar_generation_requests(status,lease_until);
CREATE TABLE IF NOT EXISTS app.avatar_daily_slots (
 user_id text NOT NULL REFERENCES app.participants(user_id), target_day date NOT NULL,
 slot integer NOT NULL CHECK(slot BETWEEN 0 AND 2), conversation_id uuid NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(user_id,target_day,slot),
 UNIQUE(user_id,target_day,conversation_id),
 FOREIGN KEY(user_id,conversation_id) REFERENCES app.avatar_conversations(user_id,conversation_id)
);
ALTER TABLE app.avatar_daily_slots ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON app.avatar_daily_slots FROM PUBLIC,anon,authenticated;
DO $$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['avatar_api_sessions','avatar_api_login_attempts','avatar_daily_targets','avatar_generation_requests'] LOOP
   EXECUTE format('ALTER TABLE private.%I ENABLE ROW LEVEL SECURITY',t);
   EXECUTE format('REVOKE ALL ON private.%I FROM PUBLIC,anon,authenticated',t);
 END LOOP;
END $$;
-- No existing participant, credential, dialogue, correction, value or vector rows are changed.
-- No users are opted into the schedule automatically.
COMMIT;
