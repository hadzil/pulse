"""Restricted PostgreSQL access for the local handoff services."""

import os
import re

import psycopg
from psycopg.rows import dict_row


SCHEMA = "pulse_review_handoff"
DASHBOARD = "pulse_review_dashboard"
OPERATOR = "pulse_review_operator"
PAGE_SIZE = 25
MAX_PAGE = 100


def operator_name():
    name = os.getenv("HANDOFF_OPERATOR_USER", OPERATOR)
    if not re.fullmatch(r"pulse_review_operator(?:_[a-z0-9_]{1,32})?", name):
        raise ValueError("Invalid handoff operator login.")
    return name


def from_env(kind):
    return {
        "host": os.getenv("HANDOFF_DB_HOST", "localhost"),
        "port": os.getenv("HANDOFF_DB_PORT", "5432"),
        "dbname": os.getenv("HANDOFF_DB_NAME", "pulse"),
        "user": DASHBOARD if kind == "dashboard" else operator_name(),
        "password": os.environ[f"HANDOFF_{kind.upper()}_PASSWORD"],
    }


def connect(settings, *, readonly=True):
    mode = " -c default_transaction_read_only=on" if readonly else ""
    return psycopg.connect(**settings, row_factory=dict_row, connect_timeout=3,
                           options=f"-c statement_timeout=2500 -c lock_timeout=1500{mode}")


def reviews(settings, page):
    if not 1 <= page <= MAX_PAGE:
        raise ValueError("Review page is outside the allowed range.")
    with connect(settings) as conn:
        return conn.execute("""
            SELECT * FROM pulse_review_handoff.review_index
            ORDER BY finished_at DESC, review_id DESC LIMIT %s OFFSET %s
            """, (PAGE_SIZE + 1, (page - 1) * PAGE_SIZE)).fetchall()


def review(settings, review_id):
    with connect(settings) as conn:
        return conn.execute("""
            SELECT * FROM pulse_review_handoff.review_details WHERE review_id = %s
            """, (review_id,)).fetchone()


def correction(settings, correction_id):
    with connect(settings) as conn:
        return conn.execute("""
            SELECT * FROM pulse_review_handoff.correction_details WHERE correction_id = %s
            """, (correction_id,)).fetchone()


def decide(settings, correction_id, decision):
    with connect(settings, readonly=False) as conn:
        conn.execute("""
            INSERT INTO pulse_review_handoff.decisions (correction_id, decision) VALUES (%s, %s)
            """, (correction_id, decision))
