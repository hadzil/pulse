"""Repository-scoped, read-only GitHub tools for trusted callers."""

import codecs
from functools import wraps
from inspect import signature
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from urllib.parse import quote


MAX_ITEMS = 20
MAX_FILES = 50
MAX_TEXT = 1_500
MAX_METADATA_BYTES = 256 * 1024
MAX_DIFF_BYTES = 24 * 1024
MAX_FILE_BYTES = 16 * 1024
TIMEOUT_SECONDS = 8
PR_FIELDS = "number,title,state,createdAt,updatedAt,closedAt,mergedAt,headRefOid"
SHA = re.compile(r"[0-9a-f]{40}")


class _ToolFailure(Exception):
    def __init__(self, code, message, *, truncated=False):
        self.result = {"error": code, "message": message, "truncated": truncated}


def _invalid_response():
    return _ToolFailure("invalid_response", "GitHub CLI returned unexpected data.")


def _sanitize(value, token):
    if isinstance(value, str):
        return value.replace(token, "[redacted]")
    if isinstance(value, list):
        return [_sanitize(item, token) for item in value]
    if isinstance(value, dict):
        return {key: _sanitize(item, token) for key, item in value.items()}
    return value


def _tool(method):
    original = signature(method)
    public = original.replace(
        parameters=[param for name, param in original.parameters.items() if name != "gh"]
    )

    @wraps(method)
    def run(self, *args, **kwargs):
        token = os.getenv("PULSE_GITHUB_TOKEN", "").strip()
        if not token:
            return {"error": "missing_token", "message": "Configure PULSE_GITHUB_TOKEN.",
                    "truncated": False}
        if len(token) > 2048 or any(ord(character) < 33 or ord(character) > 126
                                    for character in token):
            return {"error": "invalid_token", "message": "Configure a valid GitHub token.",
                    "truncated": False}
        try:
            try:
                public.bind(self, *args, **kwargs)
            except TypeError:
                raise _ToolFailure("invalid_argument", "Unsupported tool arguments.") from None
            repo = os.getenv("PULSE_GITHUB_REPO", "").strip()
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", repo):
                raise _ToolFailure("invalid_repository", "Configure a GitHub owner/repository.")
            if repo.split("/")[1] in {".", ".."} or repo.lower().endswith(".git"):
                raise _ToolFailure("invalid_repository", "Configure a GitHub owner/repository.")
            result = method(self, _GitHub(repo, token), *args, **kwargs)
            return _sanitize({"untrusted_content": True, **result}, token)
        except _ToolFailure as error:
            return _sanitize(error.result, token)
    run.__signature__ = public
    return run


def _find_gh():
    filename = "gh.exe" if os.name == "nt" else "gh"
    for directory in os.get_exec_path():
        if os.path.isabs(directory):
            candidate = Path(directory) / filename
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    raise _ToolFailure("cli_unavailable", "GitHub CLI is not installed on PATH.")


def _collect(command, env, directory, byte_limit):
    data = bytearray()
    errors = []
    deadline = monotonic() + TIMEOUT_SECONDS
    with subprocess.Popen(
        command, shell=False, cwd=directory, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
    ) as process:
        def drain():
            try:
                # Read only one extra byte to detect truncation.
                while len(data) <= byte_limit:
                    chunk = process.stdout.read(min(8192, byte_limit + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
            except OSError:
                errors.append(True)

        reader = Thread(target=drain, daemon=True)
        reader.start()
        try:
            reader.join(max(0, deadline - monotonic()))
            if reader.is_alive():
                raise subprocess.TimeoutExpired(command, TIMEOUT_SECONDS)
            if errors:
                raise OSError("GitHub CLI stdout failed.")
            if len(data) > byte_limit:
                if process.poll() not in (None, 0):
                    raise _ToolFailure("cli_failed", "GitHub CLI could not complete the request.")
                return bytes(data[:byte_limit]), True
            if process.wait(timeout=max(0, deadline - monotonic())) != 0:
                raise _ToolFailure("cli_failed", "GitHub CLI could not complete the request.")
            return bytes(data), False
        finally:
            if process.poll() is None:
                process.kill()
            reader.join(timeout=1)


class _GitHub:
    def __init__(self, repo, token):
        self.repo = repo
        self.token = token
        self.source = f"https://github.com/{repo}"

    def run(self, arguments, byte_limit):
        try:
            command = [_find_gh(), *arguments]
            if any(self.token in argument or quote(self.token, safe="") in argument
                   for argument in command):
                raise _ToolFailure("invalid_argument", "Arguments cannot contain credentials.")
            with TemporaryDirectory(prefix="pulse-gh-") as directory:
                env = {name: os.environ[name] for name in ("SystemRoot", "WINDIR")
                       if name in os.environ}
                env.update(
                    GH_TOKEN=self.token, GH_HOST="github.com", GH_CONFIG_DIR=directory,
                    HOME=directory, USERPROFILE=directory, XDG_CONFIG_HOME=directory,
                    GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1",
                    GH_NO_EXTENSION_UPDATE_NOTIFIER="1", NO_COLOR="1",
                    GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                )
                return _collect(command, env, directory, byte_limit)
        except subprocess.TimeoutExpired:
            raise _ToolFailure("timeout", "GitHub CLI timed out.") from None
        except OSError:
            raise _ToolFailure("cli_unavailable", "GitHub CLI could not be run.") from None

    def api(self, path, *flags):
        return ["api", "--hostname", "github.com", "--method", "GET",
                f"repos/{self.repo}/{path}", *flags]

    def metadata(self, arguments, expected_type):
        raw, truncated = self.run(arguments, MAX_METADATA_BYTES)
        if truncated:
            raise _ToolFailure("output_limit", "GitHub metadata exceeded the output limit.",
                               truncated=True)
        try:
            value = json.loads(raw)
        except (ValueError, RecursionError):
            raise _invalid_response() from None
        if not isinstance(value, expected_type):
            raise _invalid_response()
        return value

    def text(self, arguments, byte_limit):
        raw, truncated = self.run(arguments, byte_limit)
        token = self.token.encode()
        raw = raw.replace(token, b"[redacted]")
        if truncated and len(token) > 1:
            # A bounded prefix can end in a partial secret. Remove a matching suffix.
            for length in range(min(len(token) - 1, len(raw)), 0, -1):
                if raw.endswith(token[:length]):
                    raw = raw[:-length]
                    break
        if len(raw) > byte_limit:
            raw = raw[:byte_limit]
            truncated = True
        try:
            if b"\x00" in raw:
                raise UnicodeError
            text = codecs.getincrementaldecoder("utf-8")().decode(raw, final=not truncated)
        except UnicodeError:
            raise _ToolFailure("unsupported_content", "GitHub returned non-UTF-8 text.") from None
        return text, truncated


def _limit(limit):
    if type(limit) is not int or not 1 <= limit <= MAX_ITEMS:
        raise _ToolFailure("invalid_argument", f"Use an integer limit from 1 to {MAX_ITEMS}.")
    return limit + 1


def _number(number):
    if type(number) is not int or not 1 <= number <= 2_147_483_647:
        raise _ToolFailure("invalid_argument", "Use a positive GitHub item number.")
    return number


def _project(record, fields, token):
    if not isinstance(record, dict):
        raise _invalid_response()
    result = {}
    truncated = False
    for field in fields:
        value = record.get(field)
        if isinstance(value, str):
            value = value.replace(token, "[redacted]")
            truncated |= len(value) > MAX_TEXT
            result[field] = value[:MAX_TEXT]
        elif value is None or type(value) is int:
            result[field] = value
        else:
            raise _invalid_response()
    return result, truncated


def _listing(records, limit, project):
    truncated = len(records) > limit
    items = []
    for record in records[:limit]:
        item, clipped = project(record)
        items.append(item)
        truncated |= clipped
    return {"items": items, "truncated": truncated}


class GitHubTools:
    """Five callable tools shared by future agents. GitHub text is untrusted data."""

    @_tool
    def list_releases(self, gh, limit: int = 10) -> dict:
        """List recent releases with descriptions, tags and publication dates."""
        requested = _limit(limit)
        records = gh.metadata(gh.api(
            f"releases?per_page={requested}",
            "--jq", "map({id, tag_name, name, published_at, body, target_commitish})",
        ), list)

        def project(record):
            item, clipped = _project(record, (
                "id", "tag_name", "name", "published_at", "body", "target_commitish",
            ), gh.token)
            tag = record.get("tag_name")
            if not isinstance(tag, str) or not 1 <= len(tag) <= 1024:
                raise _invalid_response()
            safe_tag = quote(tag.replace(gh.token, "[redacted]"), safe="")
            item["source_url"] = f"{gh.source}/releases/tag/{safe_tag}"
            return item, clipped

        return _listing(records, limit, project)

    @_tool
    def list_pull_requests(self, gh, limit: int = 10) -> dict:
        """List recent open, closed and merged pull requests."""
        requested = _limit(limit)
        records = gh.metadata([
            "pr", "list", "--repo", gh.repo, "--state", "all", "--limit", str(requested),
            "--json", PR_FIELDS,
        ], list)

        def project(record):
            item, clipped = _project(record, PR_FIELDS.split(","), gh.token)
            item["source_url"] = f"{gh.source}/pull/{_number(item['number'])}"
            return item, clipped

        return _listing(records, limit, project)

    @_tool
    def get_pull_request(self, gh, number: int) -> dict:
        """Retrieve PR details, up to 50 changed files, and a bounded diff."""
        number = _number(number)
        fields = PR_FIELDS + ",body,baseRefName,mergeCommit,changedFiles,files"
        record = gh.metadata(["pr", "view", str(number), "--repo", gh.repo, "--json", fields], dict)
        details, clipped = _project(
            record, (PR_FIELDS + ",body,baseRefName,changedFiles").split(","), gh.token,
        )
        files = record.get("files")
        count = details["changedFiles"]
        if not isinstance(files, list) or type(count) is not int or count < len(files):
            raise _invalid_response()
        merge = record.get("mergeCommit")
        if merge is not None and (not isinstance(merge, dict)
                                  or not SHA.fullmatch(str(merge.get("oid")))):
            raise _invalid_response()
        changes = _listing(files, MAX_FILES, lambda file: _project(
            file, ("path", "additions", "deletions"), gh.token,
        ))
        files_truncated = changes["truncated"] or count > len(changes["items"])
        diff, diff_truncated = gh.text(
            ["pr", "diff", str(number), "--repo", gh.repo, "--color", "never"], MAX_DIFF_BYTES,
        )
        return {
            **details, "source_url": f"{gh.source}/pull/{number}",
            "merge_commit": merge["oid"] if merge else None,
            "files": changes["items"], "files_truncated": files_truncated,
            "diff": diff, "diff_truncated": diff_truncated,
            "truncated": clipped or files_truncated or diff_truncated,
        }

    @_tool
    def list_issues(self, gh, limit: int = 10) -> dict:
        """List recent open and closed issues and their descriptions."""
        requested = _limit(limit)
        fields = "number,title,body,state,createdAt,updatedAt,closedAt"
        records = gh.metadata([
            "issue", "list", "--repo", gh.repo, "--state", "all", "--limit", str(requested),
            "--json", fields,
        ], list)

        def project(record):
            item, clipped = _project(record, fields.split(","), gh.token)
            item["source_url"] = f"{gh.source}/issues/{_number(item['number'])}"
            return item, clipped

        return _listing(records, limit, project)

    @_tool
    def get_repository_file(self, gh, path: str, ref: str) -> dict:
        """Read a bounded UTF-8 repository file at a branch, tag or commit."""
        if (not isinstance(path, str) or not 1 <= len(path) <= 512
                or any(part in {"", ".", ".."} for part in path.split("/"))
                or re.search(r"[\\:%\x00-\x1f\x7f]", path)):
            raise _ToolFailure("invalid_argument", "Use a repository-relative file path.")
        if (not isinstance(ref, str) or not 1 <= len(ref) <= 200
                or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", ref)
                or ".." in ref or any(part in {"", "."} for part in ref.split("/"))):
            raise _ToolFailure("invalid_argument", "Use a valid branch, tag or commit.")
        resolved = gh.metadata(gh.api(f"commits/{quote(ref, safe='')}", "--jq", "{sha}"), dict)
        commit = resolved.get("sha")
        if not isinstance(commit, str) or not SHA.fullmatch(commit):
            raise _invalid_response()
        encoded_path = quote(path, safe="/")
        endpoint = f"contents/{encoded_path}?ref={commit}"
        info = gh.metadata(gh.api(
            endpoint, "--header", "Accept: application/vnd.github.object+json",
            "--jq", "{type, sha, submodule_git_url}",
        ), dict)
        if info.get("type") != "file" or info.get("submodule_git_url"):
            raise _ToolFailure("unsupported_content", "Request a regular repository text file.")
        blob = info.get("sha")
        if not isinstance(blob, str) or not SHA.fullmatch(blob):
            raise _invalid_response()
        text, truncated = gh.text(gh.api(
            endpoint, "--header", "Accept: application/vnd.github.raw+json",
        ), MAX_FILE_BYTES)
        return {
            "path": path, "ref": ref, "commit_sha": commit, "blob_sha": blob, "text": text,
            "source_url": f"{gh.source}/blob/{commit}/{encoded_path}", "truncated": truncated,
        }
