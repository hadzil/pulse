CREATE SCHEMA IF NOT EXISTS pulse_support_trace;

CREATE TABLE IF NOT EXISTS pulse_support_trace.investigations (
    id uuid PRIMARY KEY,
    conversation_id uuid NOT NULL,
    question text NOT NULL,
    model text NOT NULL,
    started_at timestamptz NOT NULL,
    limits jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS support_investigations_by_conversation
    ON pulse_support_trace.investigations (conversation_id, started_at);

CREATE TABLE IF NOT EXISTS pulse_support_trace.tool_attempts (
    investigation_id uuid NOT NULL REFERENCES pulse_support_trace.investigations (id),
    ordinal integer NOT NULL CHECK (ordinal > 0),
    round_number integer NOT NULL CHECK (round_number > 0),
    tool text NOT NULL,
    arguments jsonb,
    started_at timestamptz NOT NULL,
    finished_at timestamptz NOT NULL,
    error text,
    evidence_id text,
    result jsonb,
    sources jsonb NOT NULL,
    truncated boolean NOT NULL,
    model_truncated boolean NOT NULL,
    PRIMARY KEY (investigation_id, ordinal),
    UNIQUE (investigation_id, evidence_id),
    CHECK ((error IS NULL) = (evidence_id IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS pulse_support_trace.answers (
    investigation_id uuid PRIMARY KEY REFERENCES pulse_support_trace.investigations (id),
    finished_at timestamptz NOT NULL,
    answer text NOT NULL,
    qualified boolean NOT NULL,
    stop_reason text,
    citations jsonb NOT NULL,
    usage jsonb NOT NULL
);
