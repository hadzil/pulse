import inspect
from io import BytesIO
import json
from pathlib import Path
import subprocess
from threading import Event
from unittest.mock import Mock

import pytest

from pulse_github import tools


TOKEN = "synthetic-github-token-for-tests"
REPO = "example/pulse"
SHA = "a" * 40
BLOB = "b" * 40


class Process:
    def __init__(self, value=None, *, output=None, code=0):
        self.stdout = BytesIO(output if output is not None else json.dumps(value).encode())
        self.code = code
        self.killed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stdout.close()

    def wait(self, timeout=None):
        return self.code

    def poll(self):
        return self.code

    def kill(self):
        self.killed = True
        self.code = -1


@pytest.fixture
def github(monkeypatch):
    monkeypatch.setenv("PULSE_GITHUB_TOKEN", TOKEN)
    monkeypatch.setenv("PULSE_GITHUB_REPO", REPO)
    monkeypatch.setattr(tools, "_find_gh", lambda: "absolute-gh-test-binary")
    popen = Mock(side_effect=AssertionError("Unexpected subprocess"))
    monkeypatch.setattr(tools.subprocess, "Popen", popen)
    return tools.GitHubTools(), popen


def test_list_commands_scope_and_untrusted_results(github, monkeypatch):
    client, popen = github
    monkeypatch.setenv("GH_TOKEN", "developer-token")
    monkeypatch.setenv("GITHUB_TOKEN", "fallback-token")
    monkeypatch.setenv("GH_CONFIG_DIR", "developer-config")
    monkeypatch.setenv("GH_HOST", "enterprise.example.com")
    monkeypatch.setenv("GH_DEBUG", "api")
    monkeypatch.setenv("PGPASSWORD", "unrelated-database-password")
    popen.side_effect = [
        Process([
            {"id": 4, "tag_name": "v0.2.1", "body": "Release notes", "published_at": "2026-11-16"},
            {"id": 3, "tag_name": "v0.2.0"},
        ]),
        Process([{"number": 3, "title": "Fix", "state": "MERGED", "headRefOid": SHA}]),
        Process([{"number": 9, "state": "CLOSED", "body": "a" * (tools.MAX_TEXT + 1)}]),
    ]

    releases = client.list_releases(1)
    assert releases["untrusted_content"] is True
    assert releases["truncated"] is True
    assert releases["items"][0]["source_url"] == "https://github.com/example/pulse/releases/tag/v0.2.1"
    assert releases["items"][0]["body"] == "Release notes"
    assert releases["items"][0]["published_at"] == "2026-11-16"
    prs = client.list_pull_requests()
    assert prs["items"][0]["state"] == "MERGED"
    assert prs["items"][0]["headRefOid"] == SHA
    issues = client.list_issues()
    assert issues["items"][0]["state"] == "CLOSED"
    assert issues["items"][0]["source_url"] == "https://github.com/example/pulse/issues/9"
    assert issues["truncated"] and len(issues["items"][0]["body"]) == tools.MAX_TEXT

    release, pr, issue = popen.call_args_list
    assert release.args[0][1:8] == [
        "api", "--hostname", "github.com", "--method", "GET",
        "repos/example/pulse/releases?per_page=2", "--jq",
    ]
    assert pr.args[0][1:9] == ["pr", "list", "--repo", REPO, "--state", "all", "--limit", "11"]
    assert issue.args[0][1:9] == ["issue", "list", "--repo", REPO, "--state", "all", "--limit", "11"]
    for call in popen.call_args_list:
        env = call.kwargs["env"]
        assert env["GH_TOKEN"] == TOKEN
        assert env["GH_HOST"] == "github.com"
        assert env["GH_CONFIG_DIR"] == env["HOME"] == call.kwargs["cwd"]
        assert not Path(env["GH_CONFIG_DIR"]).exists()
        assert {"GITHUB_TOKEN", "GH_DEBUG", "PGPASSWORD"}.isdisjoint(env)
        assert TOKEN not in " ".join(call.args[0])
        assert call.kwargs["shell"] is False
        assert call.kwargs["stdin"] == call.kwargs["stderr"] == subprocess.DEVNULL


def test_pull_request_details_and_bounded_stream_collection(github):
    client, popen = github
    diff = Process(output=b"+" * (tools.MAX_DIFF_BYTES + 100_000), code=None)
    diff.stdout.read = Mock(wraps=diff.stdout.read)
    popen.side_effect = [
        Process({
            "number": 11, "title": "Fix", "state": "MERGED", "changedFiles": 51,
            "baseRefName": "main",
            "files": [{"path": f"file-{index}.py"} for index in range(50)],
            "mergeCommit": {"oid": SHA},
        }),
        diff,
    ]
    result = client.get_pull_request(11)
    assert result["source_url"] == "https://github.com/example/pulse/pull/11"
    assert result["merge_commit"] == SHA
    assert result["baseRefName"] == "main"
    assert len(result["files"]) == 50 and result["files_truncated"] is True
    assert len(result["diff"]) == tools.MAX_DIFF_BYTES
    assert result["diff_truncated"] is True and result["truncated"] is True
    assert sum(call.args[0] for call in diff.stdout.read.call_args_list) == tools.MAX_DIFF_BYTES + 1
    assert diff.killed
    assert popen.call_args.args[0][1:] == ["pr", "diff", "11", "--repo", REPO, "--color", "never"]


def test_file_pins_ref_and_caps_utf8(github):
    client, popen = github
    popen.side_effect = [
        Process({"sha": SHA}),
        Process({"type": "file", "sha": BLOB}),
        Process(output=b"x" * (tools.MAX_FILE_BYTES - 1) + "é".encode()),
    ]
    result = client.get_repository_file(".github/My file.md", "refs/tags/v0.2.1")
    assert result["commit_sha"] == SHA and result["blob_sha"] == BLOB
    assert result["text"] == "x" * (tools.MAX_FILE_BYTES - 1)
    assert result["truncated"] is True
    assert result["source_url"] == f"https://github.com/{REPO}/blob/{SHA}/.github/My%20file.md"
    commands = [call.args[0] for call in popen.call_args_list]
    assert commands[0][6] == f"repos/{REPO}/commits/refs%2Ftags%2Fv0.2.1"
    assert commands[1][6] == commands[2][6] == f"repos/{REPO}/contents/.github/My%20file.md?ref={SHA}"
    assert all(command[1:6] == ["api", "--hostname", "github.com", "--method", "GET"]
               for command in commands)


def test_only_five_public_tools_and_invalid_arguments_never_launch(github):
    client, popen = github
    assert {name for name in dir(client) if not name.startswith("_")} == {
        "list_releases", "list_pull_requests", "get_pull_request", "list_issues",
        "get_repository_file",
    }
    assert tuple(inspect.signature(client.get_repository_file).parameters) == ("path", "ref")
    for result in (
        client.list_releases(repo="other/repo"),
        client.list_pull_requests(state="all"),
        client.list_releases(21),
        client.list_issues(True),
        client.get_pull_request("https://github.com/other/repo/pull/1"),
        client.get_pull_request("--web"),
        client.get_repository_file("../.env", "main"),
        client.get_repository_file("a/%2e%2e/.env", "main"),
        client.get_repository_file("https://example.com/a", "main"),
        client.get_repository_file("README.md", "--help"),
        client.get_repository_file("README.md", "main?method=POST"),
        client.get_repository_file("README.md", TOKEN),
    ):
        assert result["error"] == "invalid_argument"
        assert TOKEN not in json.dumps(result)
    popen.assert_not_called()


@pytest.mark.parametrize("repo", ["evil.com/example/pulse", "example/../pulse",
                                  "example/pulse?state=all", "example/.."])
def test_invalid_configured_repository(github, monkeypatch, repo):
    client, popen = github
    monkeypatch.setenv("PULSE_GITHUB_REPO", repo)
    assert client.list_releases()["error"] == "invalid_repository"
    popen.assert_not_called()


def test_missing_dedicated_token_never_falls_back(github, monkeypatch):
    client, popen = github
    monkeypatch.delenv("PULSE_GITHUB_TOKEN")
    monkeypatch.setenv("GH_TOKEN", "developer-token")
    monkeypatch.setenv("GITHUB_TOKEN", "other-token")
    monkeypatch.setenv("GH_CONFIG_DIR", "developer-config")
    assert client.list_issues()["error"] == "missing_token"
    popen.assert_not_called()


def test_timeout_kills_subprocess(github, monkeypatch):
    client, popen = github
    monkeypatch.setattr(tools, "TIMEOUT_SECONDS", 0.02)
    blocked = Event()
    process = Process(code=None)
    process.stdout = Mock()
    process.stdout.read.side_effect = lambda _: blocked.wait(2) and b""

    def kill():
        process.killed = True
        process.code = -1
        blocked.set()

    process.kill = kill
    popen.side_effect = [process]
    assert client.list_issues()["error"] == "timeout"
    assert process.killed


def test_cli_failures_and_output_limits_never_return_raw_output(github):
    client, popen = github
    popen.side_effect = [
        Process(output=f"error with {TOKEN}".encode(), code=1),
        OSError(f"could not start with {TOKEN}"),
        Process(output=b"[" + TOKEN.encode() + b"x" * tools.MAX_METADATA_BYTES),
        Process(output=b"[" + TOKEN.encode()),
    ]
    for expected in ("cli_failed", "cli_unavailable", "output_limit", "invalid_response"):
        result = client.list_issues()
        assert result["error"] == expected
        assert result["truncated"] == (expected == "output_limit")
        assert TOKEN not in json.dumps(result)


def test_secrets_redacted_before_clipping_and_at_stream_boundary(github):
    client, popen = github
    popen.side_effect = [
        Process([{"number": 4, "body": "x" * (tools.MAX_TEXT - 5) + TOKEN}]),
        Process({"sha": SHA}),
        Process({"type": "file", "sha": BLOB}),
        Process(output=TOKEN.encode() + b"x" * (tools.MAX_FILE_BYTES - len(TOKEN) - 5)
                + TOKEN.encode()),
    ]
    issue = client.list_issues()
    file = client.get_repository_file("README.md", "main")
    assert "[red" in issue["items"][0]["body"] and issue["truncated"]
    assert file["text"].startswith("[redacted]") and file["text"].endswith("x")
    assert TOKEN not in json.dumps([issue, file])


def test_rejects_submodules_and_binary_content(github):
    client, popen = github
    popen.side_effect = [
        Process({"sha": SHA}),
        Process({"type": "file", "sha": BLOB, "submodule_git_url": "https://elsewhere"}),
        Process({"sha": SHA}),
        Process({"type": "file", "sha": BLOB}),
        Process(output=b"binary\x00data"),
    ]
    assert client.get_repository_file("vendor/module", "main")["error"] == "unsupported_content"
    assert popen.call_count == 2
    assert client.get_repository_file("binary", "main")["error"] == "unsupported_content"
