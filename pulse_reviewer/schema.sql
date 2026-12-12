CREATE SCHEMA IF NOT EXISTS pulse_review;

CREATE TABLE IF NOT EXISTS pulse_review.jobs (
    id uuid PRIMARY KEY,
    investigation_id uuid NOT NULL REFERENCES pulse_support_trace.answers (investigation_id),
    trigger text NOT NULL CHECK (trigger IN ('automatic', 'manual')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    attempt integer NOT NULL DEFAULT 0 CHECK (attempt BETWEEN 0 AND 3),
    claim_token uuid,
    lease_until timestamptz,
    finished_at timestamptz,
    CHECK ((status = 'running') = (claim_token IS NOT NULL AND lease_until IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_automatic_review
    ON pulse_review.jobs (investigation_id) WHERE trigger = 'automatic';
CREATE INDEX IF NOT EXISTS review_job_queue ON pulse_review.jobs (status, available_at);

CREATE TABLE IF NOT EXISTS pulse_review.executions (
    job_id uuid NOT NULL REFERENCES pulse_review.jobs (id),
    attempt integer NOT NULL,
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (job_id, attempt)
);

CREATE TABLE IF NOT EXISTS pulse_review.execution_outcomes (
    job_id uuid NOT NULL,
    attempt integer NOT NULL,
    finished_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    error text,
    usage jsonb NOT NULL,
    PRIMARY KEY (job_id, attempt),
    FOREIGN KEY (job_id, attempt) REFERENCES pulse_review.executions (job_id, attempt)
);

CREATE TABLE IF NOT EXISTS pulse_review.tool_attempts (
    job_id uuid NOT NULL,
    attempt integer NOT NULL,
    ordinal integer NOT NULL,
    trace jsonb NOT NULL,
    PRIMARY KEY (job_id, attempt, ordinal),
    FOREIGN KEY (job_id, attempt) REFERENCES pulse_review.executions (job_id, attempt)
);

ALTER TABLE pulse_review.execution_outcomes
    ADD COLUMN IF NOT EXISTS diagnostics jsonb;

CREATE TABLE IF NOT EXISTS pulse_review.results (
    job_id uuid PRIMARY KEY REFERENCES pulse_review.jobs (id),
    finished_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    verdict text NOT NULL CHECK (verdict IN ('correct', 'incorrect', 'inconclusive')),
    report jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS pulse_review.corrections (
    id uuid PRIMARY KEY,
    job_id uuid NOT NULL UNIQUE REFERENCES pulse_review.results (job_id),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    content text NOT NULL CHECK (length(content) BETWEEN 1 AND 1500),
    citations jsonb NOT NULL,
    status text GENERATED ALWAYS AS ('pending'::text) STORED
);
