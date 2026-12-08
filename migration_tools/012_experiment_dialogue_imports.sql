-- Requires 010 and 011. One import identity per evaluation and self utterance.
BEGIN;
CREATE TABLE IF NOT EXISTS experiment.dialogue_imports (
 evaluation_id uuid NOT NULL REFERENCES experiment.evaluations(evaluation_id),
 turn integer NOT NULL CHECK(turn IN (2,4,6)),
 experiment_id uuid NOT NULL REFERENCES experiment.runs(experiment_id),
 user_id text NOT NULL REFERENCES app.participants(user_id),
 checkpoint text NOT NULL CHECK(checkpoint IN ('T0','T1','T2','T3')),
 correction_id text NOT NULL UNIQUE,
 job_id uuid NOT NULL UNIQUE REFERENCES private.correction_jobs(job_id),
 imported_at timestamptz NOT NULL DEFAULT now(),synced_at timestamptz,
 progress jsonb NOT NULL,payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object'),
 PRIMARY KEY(evaluation_id,turn),
 FOREIGN KEY(user_id,correction_id) REFERENCES app.correction_evidence(user_id,correction_id)
);
CREATE INDEX IF NOT EXISTS dialogue_imports_participant ON experiment.dialogue_imports(user_id,imported_at);
ALTER TABLE experiment.dialogue_imports ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON experiment.dialogue_imports FROM PUBLIC,anon,authenticated;
COMMIT;
