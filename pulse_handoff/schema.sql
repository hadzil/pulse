CREATE SCHEMA IF NOT EXISTS pulse_review_handoff;

CREATE TABLE IF NOT EXISTS pulse_review_handoff.decisions (
    correction_id uuid PRIMARY KEY REFERENCES pulse_review.corrections (id),
    decision text NOT NULL CHECK (decision IN ('approved', 'rejected')),
    operator_id name NOT NULL DEFAULT SESSION_USER,
    decided_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE OR REPLACE VIEW pulse_review_handoff.review_index AS
SELECT j.id AS review_id, r.finished_at, r.verdict,
       left(i.question, 240) AS question, length(i.question) > 240 AS question_truncated
FROM pulse_review.results r
JOIN pulse_review.jobs j ON j.id = r.job_id
JOIN pulse_support_trace.investigations i ON i.id = j.investigation_id;

CREATE OR REPLACE VIEW pulse_review_handoff.correction_details AS
SELECT c.id AS correction_id, c.job_id AS review_id, c.content,
       CASE WHEN octet_length(c.citations::text) <= 65536 THEN c.citations END AS citations,
       coalesce(d.decision, 'pending') AS status, d.operator_id, d.decided_at
FROM pulse_review.corrections c
LEFT JOIN pulse_review_handoff.decisions d ON d.correction_id = c.id;

CREATE OR REPLACE VIEW pulse_review_handoff.review_details AS
SELECT j.id AS review_id, j.investigation_id, r.finished_at, r.verdict,
       left(i.question, 4000) AS question, left(a.answer, 12000) AS answer,
       length(i.question) > 4000 OR length(a.answer) > 12000 AS original_truncated,
       left(r.report->>'text', 4000) AS explanation,
       CASE WHEN octet_length((r.report->'claims')::text) <= 32768
            THEN r.report->'claims' END AS claims,
       CASE WHEN octet_length(a.citations::text) <= 65536 THEN a.citations END AS original_citations,
       CASE WHEN octet_length((r.report->'citations')::text) <= 65536
            THEN r.report->'citations' END AS review_citations,
       c.correction_id, c.content AS correction, c.citations AS correction_citations,
       c.status AS correction_status, c.operator_id, c.decided_at
FROM pulse_review.results r
JOIN pulse_review.jobs j ON j.id = r.job_id
JOIN pulse_support_trace.investigations i ON i.id = j.investigation_id
JOIN pulse_support_trace.answers a ON a.investigation_id = i.id
LEFT JOIN pulse_review_handoff.correction_details c ON c.review_id = j.id;
