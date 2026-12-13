"""Credential scrubbing, bounded evidence, and citation rendering."""

from datetime import datetime, timezone
import json
import os
import re
from urllib.parse import urlsplit

from pulse_posthog.dataset import measurement


SECRET_SETTINGS = (
    "OPENAI_API_KEY", "MCP_DB_PASSWORD", "SUPPORT_DB_PASSWORD", "PULSE_GITHUB_TOKEN",
    "POSTHOG_PERSONAL_API_KEY", "POSTHOG_PROJECT_API_KEY", "POSTGRES_PASSWORD",
    "PGPASSWORD", "SESSION_SECRET", "DISCORD_BOT_TOKEN",
    "REVIEWER_OPENAI_API_KEY", "REVIEWER_DB_PASSWORD",
)
SECRET_TEXT = re.compile(
    r"(?i)\b(?:sk-[A-Za-z0-9_-]{8,}|ph[csx]_[A-Za-z0-9_-]+|"
    r"gh[pousr]_[A-Za-z0-9_-]+|github_pat_[A-Za-z0-9_-]+|"
    r"bearer\s+[^\s,;]+|(?:[A-Za-z0-9_]*?(?:password|api[_ -]?key|token|secret|credential))"
    r"[\"']?\s*[:=]\s*(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s,;]+))"
)
PRIVATE_KEY = re.compile(r"-----BEGIN [^-\r\n]*PRIVATE KEY-----[\s\S]*?"
                         r"(?:-----END [^-\r\n]*PRIVATE KEY-----|\Z)")
SECRET_FIELD = re.compile(r"password|secret|credential|authorization|apikey|token", re.I)
LINK = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://|mailto:|www\.|\]\s*\(|<[^>]+>|\[\s*E[0-9]")
VIEW_NAMES = {"pulse_support.accounts", "pulse_support.shared_lists", "pulse_support.task_summaries"}
EVIDENCE_BYTES = 16_384
MODEL_EVIDENCE_BYTES = 4_096
NO_ANSWER = "I couldn't establish an answer from the available evidence."


def utc_now():
    return datetime.now(timezone.utc)


def json_text(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


class Redactor:
    def __init__(self, secrets=()):
        self.secrets = sorted({secret for secret in secrets if secret}, key=len, reverse=True)

    @classmethod
    def from_env(cls):
        return cls(os.getenv(name, "") for name in SECRET_SETTINGS)

    def text(self, value):
        for secret in self.secrets:
            value = value.replace(secret, "[redacted]")
        value = PRIVATE_KEY.sub("[redacted]", value)
        return SECRET_TEXT.sub("[redacted]", value).replace("\x00", "")

    def clean(self, value, depth=0):
        if depth > 12:
            return "[nested data omitted]"
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.clean(item, depth + 1) for item in value]
        if isinstance(value, dict):
            return {
                self.text(key): self.clean(item, depth + 1)
                for key, item in value.items()
                if isinstance(key, str)
                and not SECRET_FIELD.search(re.sub(r"[^a-zA-Z]", "", key))
            }
        if type(value) in (float, int, bool) or value is None:
            return value
        return None


def bounded(value, size):
    encoded = json_text(value)
    if len(encoded) <= size:
        return value, False
    # Keep a bounded, structured prefix wrapper. Never include a partial JSON object.
    prefix = encoded[:max(0, (size - 32) // 2)]
    return {"preview": prefix}, True


def source_refs(tool, result, repo):
    if tool.startswith("github_"):
        items = result.get("items")
        candidates = items if isinstance(items, list) else [result]
        refs = []
        for item in candidates[:20]:
            if not isinstance(item, dict):
                continue
            url = item.get("source_url")
            if not isinstance(url, str) or not repo or len(url) > 2_500:
                continue
            try:
                parsed = urlsplit(url)
            except ValueError:
                continue
            if (parsed.scheme == "https" and parsed.netloc == "github.com"
                    and parsed.path.lower().startswith(f"/{repo.lower()}/")
                    and not parsed.query and not parsed.fragment):
                refs.append({"type": "github", "url": url,
                             **{key: item[key] for key in ("commit_sha", "headRefOid", "tag_name", "number")
                                if key in item}})
        return refs
    if tool.startswith("posthog_"):
        source = result.get("source")
        if (isinstance(source, dict) and source.get("endpoint") == "https://mcp.posthog.com/mcp"
                and type(source.get("project_id")) is int and source.get("tool") == "execute-sql"):
            return [{"type": "posthog", **source, "query": result.get("query")}]
        return []
    sources = result.get("sources")
    if not isinstance(sources, list):
        return []
    return [{"type": "postgresql", "relation": source["relation"],
             **({"user_id": source["user_id"]} if type(source.get("user_id")) is int else {})}
            for source in sources[:3] if isinstance(source, dict)
            and isinstance(source.get("relation"), str) and source["relation"] in VIEW_NAMES]


class EvidenceRegistry:
    def __init__(self, redactor, repo="", *, prefix=""):
        self.redactor = redactor
        self.repo = repo
        self.entries = {}
        self.prefix = prefix

    def prepare(self, name, args, result):
        cleaned = self.redactor.clean(result)
        sources = source_refs(name, cleaned, self.repo)
        safe_result, clipped = bounded(cleaned, EVIDENCE_BYTES)
        return {
            "evidence_id": f"{self.prefix}E{len(self.entries) + 1}", "tool": name, "arguments": args,
            "result": safe_result, "sources": sources, "retrieved_at": utc_now().isoformat(),
            "truncated": clipped or any(cleaned.get(key) is True for key in
                                        ("truncated", "files_truncated", "diff_truncated")),
        }

    def add(self, entry):
        self.entries[entry["evidence_id"]] = entry

    def model_data(self, entry):
        envelope = {"evidence_id": entry["evidence_id"], "truncated": entry["truncated"]}
        budget = MODEL_EVIDENCE_BYTES
        if entry["tool"] == "posthog_event_counts":
            envelope["measurement"] = measurement(entry)
            budget -= len(json_text({**envelope, "untrusted_content": None}))
        data, clipped = bounded(entry["result"], budget)
        if clipped:
            envelope["truncated"] = True
            if "measurement" in envelope:
                envelope["measurement"]["observations"] = "incomplete"
        return {**envelope, "untrusted_content": data}

    def insufficient_measurement(self, answer):
        cited = set()
        for claim in answer["claims"]:
            if isinstance(claim, dict) and isinstance(claim.get("evidence_ids"), list):
                cited.update(eid for eid in claim["evidence_ids"]
                             if isinstance(eid, str) and eid in self.entries)
        # A citation-free fallback can also follow an empty analytics query.
        for eid in cited or self.entries:
            entry = self.entries[eid]
            if entry["tool"] == "posthog_event_counts":
                quality = measurement(entry)
                if quality["coverage"] == "outside" or quality["observations"] != "observed":
                    return True
        return False

    def render(self, answer, reason=None):
        accepted = []
        dropped = False
        cited_refs = {}
        claims = answer.get("claims", []) if isinstance(answer, dict) else []
        if not isinstance(claims, list):
            claims = []
        for claim in claims[:12]:
            if not isinstance(claim, dict):
                dropped = True
                continue
            text = self.redactor.text(claim.get("text")) if isinstance(claim.get("text"), str) else ""
            ids = claim.get("evidence_ids")
            if (not text.strip() or len(text) > 1_500 or LINK.search(text)
                    or not isinstance(ids, list) or not 1 <= len(ids) <= 8
                    or any(not isinstance(item, str) or item not in self.entries
                           or not self.entries[item]["sources"] for item in ids)):
                dropped = True
                continue
            ids = list(dict.fromkeys(ids))
            incomplete = any(self.entries[item]["truncated"] or self.entries[item].get("model_truncated")
                             for item in ids)
            for item in ids:
                cited_refs[item] = self.entries[item]["sources"]
            accepted.append(f"{' '.join(text.split())} {' '.join(f'[{item}]' for item in ids)}"
                            + (" (Evidence is incomplete.)" if incomplete else ""))
        qualified = bool(reason or dropped or not accepted
                         or any(self.entries[item]["truncated"] or self.entries[item].get("model_truncated")
                                for item in cited_refs)
                         or (isinstance(answer, dict) and answer.get("needs_more_evidence") is True))
        if not accepted:
            accepted.append(NO_ANSWER)
        elif qualified:
            accepted.append("The available evidence is insufficient to confirm every part of this answer.")
        if not cited_refs:
            cited_refs.update({
                key: entry["sources"] for key, entry in self.entries.items() if entry["sources"]
            })
        if cited_refs:
            accepted.append("Sources")
            for evidence_id, refs in cited_refs.items():
                labels = []
                for ref in refs:
                    if ref["type"] == "github":
                        labels.append(ref["url"])
                    elif ref["type"] == "posthog":
                        labels.append(f"PostHog project {ref['project_id']}, {ref['tool']}")
                    else:
                        user = f", user {ref['user_id']}" if "user_id" in ref else ""
                        labels.append(f"{ref['relation']}{user}")
                accepted.append(f"[{evidence_id}] " + "; ".join(labels))
        return {"text": "\n\n".join(accepted), "qualified": qualified, "citations": cited_refs}
