-- Manual, additive migration after SQL019. No existing originals are rewritten.
BEGIN;
CREATE TABLE IF NOT EXISTS app.avatar_tacit_reviews (
 company_id text NOT NULL CHECK(company_id='onishi-cork'), review_id uuid NOT NULL,
 fingerprint text NOT NULL, payload jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(company_id,review_id), UNIQUE(company_id,fingerprint)
);
CREATE TABLE IF NOT EXISTS app.avatar_tacit_entries (
 company_id text NOT NULL CHECK(company_id='onishi-cork'), knowledge_id uuid NOT NULL,
 revision integer NOT NULL CHECK(revision>0), payload jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(company_id,knowledge_id)
);
CREATE TABLE IF NOT EXISTS app.avatar_tacit_changes (
 company_id text NOT NULL CHECK(company_id='onishi-cork'), change_id uuid NOT NULL,
 knowledge_id uuid NOT NULL, review_id uuid NOT NULL, proposal_id uuid NOT NULL,
 actor text NOT NULL, before_payload jsonb, after_payload jsonb NOT NULL,
 ai_proposal jsonb NOT NULL, decision jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(company_id,change_id), UNIQUE(company_id,review_id,proposal_id),
 FOREIGN KEY(company_id,knowledge_id) REFERENCES app.avatar_tacit_entries(company_id,knowledge_id),
 FOREIGN KEY(company_id,review_id) REFERENCES app.avatar_tacit_reviews(company_id,review_id)
);
CREATE INDEX IF NOT EXISTS avatar_tacit_changes_entry ON app.avatar_tacit_changes(company_id,knowledge_id,created_at);
DO $$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['avatar_tacit_reviews','avatar_tacit_entries','avatar_tacit_changes'] LOOP
  EXECUTE format('ALTER TABLE app.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON app.%I FROM PUBLIC,anon,authenticated',t);
 END LOOP;
END $$;
COMMENT ON TABLE app.avatar_tacit_reviews IS 'Admin-only immutable source snapshots and AI drafts; decisions are separate from the AI original. Not personal RAG.';
COMMENT ON TABLE app.avatar_tacit_changes IS 'Append-only before/after audit with administrator identity and exact supporting originals.';
COMMIT;
