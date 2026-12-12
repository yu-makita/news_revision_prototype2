-- Additive only. Apply manually; no existing conversations or feedback are rewritten.
BEGIN;
ALTER TABLE private.avatar_daily_targets ADD COLUMN IF NOT EXISTS dialogue_mode text NOT NULL DEFAULT 'normal'
 CHECK(dialogue_mode IN ('normal','onishi'));
ALTER TABLE private.avatar_generation_requests ADD COLUMN IF NOT EXISTS dialogue_mode text NOT NULL DEFAULT 'normal'
 CHECK(dialogue_mode IN ('normal','onishi'));
CREATE TABLE IF NOT EXISTS app.avatar_tacit_knowledge (
 user_id text NOT NULL, company_id text NOT NULL CHECK(company_id='onishi-cork'),
 knowledge_id uuid NOT NULL, root_id uuid NOT NULL, feedback_id uuid NOT NULL,
 source_id text NOT NULL, message_id text NOT NULL, version_id uuid NOT NULL,
 proposal_index integer NOT NULL CHECK(proposal_index>=0), proposal jsonb NOT NULL,
 original_text text NOT NULL, original_reason text NOT NULL DEFAULT '',
 context_text text NOT NULL DEFAULT '', content text NOT NULL,
 claim_type text NOT NULL CHECK(claim_type IN ('unspecified','experience','hypothesis','measured','verified')),
 status text NOT NULL DEFAULT 'proposed' CHECK(status IN ('proposed','confirmed','rejected')),
 created_at timestamptz NOT NULL DEFAULT now(), confirmed_at timestamptz,
 PRIMARY KEY(user_id,company_id,knowledge_id),
 UNIQUE(user_id,company_id,feedback_id,proposal_index),
 FOREIGN KEY(user_id,root_id) REFERENCES app.avatar_conversations(user_id,conversation_id),
 CHECK(length(trim(content))>0), CHECK(status<>'confirmed' OR confirmed_at IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS avatar_tacit_owner_status ON app.avatar_tacit_knowledge(user_id,company_id,status,created_at);
ALTER TABLE app.avatar_tacit_knowledge ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON app.avatar_tacit_knowledge FROM PUBLIC,anon,authenticated;
COMMENT ON TABLE app.avatar_tacit_knowledge IS 'Owner-private company knowledge proposals. Only explicit human confirmation makes a record usable. Claim type is participant-declared, not external verification.';
CREATE OR REPLACE VIEW rag.pgvector_searchable WITH(security_invoker=true) AS
SELECT m.memory_id,v.*
FROM rag.pgvector_memories m JOIN rag.pgvector_heads h USING(user_id,memory_key)
JOIN rag.pgvector_versions v ON v.user_id=h.user_id AND v.memory_key=h.memory_key
 AND v.version_id=h.current_version_id
WHERE NOT v.tombstoned
AND EXISTS (SELECT 1 FROM app.participants p WHERE p.user_id=v.user_id)
AND NOT EXISTS (SELECT 1 FROM app.avatar_workspaces w, jsonb_array_elements_text(w.payload->'superseded') old(source_id)
 WHERE w.user_id=v.user_id AND old.source_id=v.metadata->>'source_id')
AND (
 v.memory_type='selection'
 OR (v.memory_type IN ('correction','dialogue_correction','style_correction')
   AND v.metadata->>'schema_version'='2' AND EXISTS (
    SELECT 1 FROM app.current_corrections c
    WHERE c.user_id=v.user_id AND c.correction_id=v.metadata->>'correction_id'
      AND c.current_revision_id=COALESCE(v.metadata->>'revision_id',v.metadata->>'correction_revision_id')
      AND c.current_fields->>'final_type'<>'unknown'
      AND ((c.current_fields->>'final_type'='style' AND v.memory_type='style_correction')
        OR (c.current_fields->>'final_type' IN ('value','content','news_opinion')
            AND v.memory_type IN ('correction','dialogue_correction')))))
 OR (v.memory_type='individual_value' AND v.metadata->>'schema_version'='2' AND EXISTS (
    SELECT 1 FROM app.current_individual_values i
    WHERE i.user_id=v.user_id AND i.individual_value_id=v.metadata->>'individual_value_id'
      AND i.correction_id=v.metadata->>'correction_id'
      AND i.correction_revision_id=v.metadata->>'correction_revision_id'
      AND i.confirmation_status=v.metadata->>'confirmation_status'))
 OR (v.memory_type IN ('avatar_correction','correction') AND EXISTS (
    SELECT 1 FROM app.avatar_corrections c
    JOIN app.avatar_conversations a USING(user_id,conversation_id)
    WHERE c.user_id=v.user_id
      AND v.metadata->>'source_id'='avatar:' || c.correction_id::text
      AND m.memory_id='avatar:' || c.correction_id::text
      AND v.metadata->>'conversation_id'=c.conversation_id::text
      AND a.payload->'messages'->c.turn_index->>'speaker'='avatar'
      AND v.text_content=c.text_content || CASE WHEN c.reason<>'' THEN E'\n理由: ' || c.reason ELSE '' END
      -- Accept the old My Avatar payload already stored as 'correction', too.
      -- Both formats require the same owner, original ID, conversation and exact original text.
      AND (v.memory_type='correction' OR
           (v.metadata->>'schema_version'='my-avatar-1'
            AND v.metadata->>'avatar_correction_id'=c.correction_id::text
            AND v.metadata->>'turn_index'=c.turn_index::text))
 ))
 OR (v.memory_type='avatar_correction' AND v.metadata->>'schema_version'='my-avatar-1' AND EXISTS (
   SELECT 1 FROM app.avatar_workspaces w,
   jsonb_array_elements(w.payload->'feedback') f
   WHERE w.user_id=v.user_id AND w.root_id::text=v.metadata->>'conversation_id'
   AND f->>'state'='confirmed' AND f->>'source_id'=v.metadata->>'source_id'
   AND f->>'source_id'='avatar-feedback:' || (f->>'id')
   AND m.memory_id=f->>'source_id' AND f->>'message_id'=v.metadata->>'message_id'
   AND f->>'kind'=v.metadata->>'feedback_kind'
   AND (NOT(f ? 'learning_route') OR f->'learning_route'->>'person_model'='true')
   AND v.text_content=CASE WHEN f ? 'learning_route' THEN f->'learning_route'->>'person_text' ELSE (f->>'text') || CASE WHEN COALESCE(f->>'reason','')<>'' THEN E'\n理由：' || (f->>'reason') ELSE '' END END
 ))

);
REVOKE ALL ON rag.pgvector_searchable FROM PUBLIC,anon,authenticated;
COMMIT;
