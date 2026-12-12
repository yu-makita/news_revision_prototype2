-- Server-owned React news workflow snapshots; existing research records are unchanged.
BEGIN;
CREATE TABLE IF NOT EXISTS private.news_api_flows (
 flow_id uuid PRIMARY KEY, user_id text NOT NULL REFERENCES app.participants(user_id),
 payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS news_api_flows_owner ON private.news_api_flows(user_id,created_at DESC);
ALTER TABLE private.news_api_flows ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON private.news_api_flows FROM PUBLIC,anon,authenticated;
COMMIT;
