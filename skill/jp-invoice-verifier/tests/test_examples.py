"""Examples produce the committed expected outputs, from a clean copy of the skill, with the network blocked."""
import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from example_cases import CASES, OFFLINE_RUNNER, SKILL, run_case

SCRIPTS = SKILL / "scripts"


@pytest.fixture
def clean_copy(tmp_path):
    dst = tmp_path / "skill"
    shutil.copytree(SKILL, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    return dst


@pytest.mark.parametrize("name", list(CASES))
def test_example_matches_expected_offline(name, clean_copy, tmp_path):
    p = run_case(name, clean_copy, tmp_path / "ledger.json")
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == json.loads((SKILL / "examples" / f"expected_{name}.json").read_text(encoding="utf-8"))
    assert not list(clean_copy.rglob("__pycache__"))                       # a run leaves nothing next to the skill
    assert not (tmp_path / "ledger.json").exists()                          # no --commit, so nothing was written


def test_expected_decisions_are_the_ones_the_docs_promise():
    got = {n: json.loads((SKILL / "examples" / f"expected_{n}.json").read_text(encoding="utf-8")) for n in CASES}
    assert {n: g["decision"] for n, g in got.items()} == {"ok": "post", "bad_tnumber": "review", "bad_tax": "review", "duplicate": "reject",
                                                          "po_match": "post", "no_registry": "review", "receipt": "post"}
    assert got["ok"]["profile"] == "v2_verify" and got["po_match"]["profile"] == "v3_verify_po"
    assert got["no_registry"]["reasons"] == ["registry:unchecked"]
    assert got["bad_tnumber"]["reasons"][0] == "check_digit:invalid"
    assert got["ok"]["unchecked_fields"] == ["invoice_number", "item_descriptions", "recipient_name"]            # never reported as passed
    assert got["po_match"]["unchecked_fields"] == []


def test_the_offline_runner_really_blocks_the_network(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text("import socket\ntry:\n    socket.create_connection(('example.com', 80), 1)\nexcept RuntimeError as e:\n    print('blocked', e)\n")
    p = subprocess.run([sys.executable, "-I", "-c", OFFLINE_RUNNER, str(probe)], capture_output=True, text=True)
    assert p.stdout.startswith("blocked network access attempted"), p


# ---- commit semantics
def _cli(args, cwd, tmp_path):
    return subprocess.run([sys.executable, "-I", str(SCRIPTS / "verify_invoice.py"), *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def test_commit_records_a_post_once_and_then_calls_the_next_copy_a_duplicate(tmp_path):
    ex = SKILL / "examples"
    ledger = tmp_path / "ledger.json"
    base = [str(ex / "invoice_ok.json"), "--registry", str(ex / "registry_example.json"), "--ledger", str(ledger)]
    first = json.loads(_cli(base + ["--commit", "--invoice-id", "inv-A", "--recorded-at", "2026-12-19T00:00:00+00:00"], ex, tmp_path).stdout)
    assert first["decision"] == "post" and first["recorded"] is True
    entries = json.loads(ledger.read_text(encoding="utf-8"))["entries"]
    assert [(e["invoice_id"], e["approved_by"], e["recorded_at"]) for e in entries] == [("inv-A", "auto", "2026-12-19T00:00:00+00:00")]
    again = json.loads(_cli(base + ["--commit", "--invoice-id", "inv-A"], ex, tmp_path).stdout)           # same id again: idempotent, still a post
    assert again["decision"] == "post" and again["recorded"] is False and len(json.loads(ledger.read_text(encoding="utf-8"))["entries"]) == 1
    other = json.loads(_cli(base + ["--commit", "--invoice-id", "inv-B"], ex, tmp_path).stdout)            # a different id with the same supplier and number
    assert other["decision"] == "reject" and other["reasons"] == ["duplicate_of:inv-A"] and other["recorded"] is False
    assert sorted(q.name for q in tmp_path.iterdir()) == ["ledger.json"]


def test_commit_never_records_a_review_without_a_named_approver_and_never_a_reject(tmp_path):
    ex = SKILL / "examples"
    ledger = tmp_path / "ledger.json"
    base = [str(ex / "invoice_bad_tax.json"), "--registry", str(ex / "registry_example.json"), "--ledger", str(ledger), "--commit"]
    r = json.loads(_cli(base, ex, tmp_path).stdout)
    assert r["decision"] == "review" and not r["recorded"] and "--human-approved" in r["commit"] and not ledger.exists()
    r = json.loads(_cli(base + ["--human-approved", "Tanaka"], ex, tmp_path).stdout)
    assert r["recorded"] is True
    e = json.loads(ledger.read_text(encoding="utf-8"))["entries"][0]
    assert e["approved_by"] == "human:Tanaka" and e["override_reasons"] == ["tax:tax_mismatch"]
    dup = json.loads(_cli([str(ex / "invoice_duplicate.json"), "--registry", str(ex / "registry_example.json"), "--ledger", str(ex / "ledger_example.json"),
                           "--commit", "--human-approved", "Tanaka"], ex, tmp_path).stdout)
    assert dup["decision"] == "reject" and not dup["recorded"] and "never recorded" in dup["commit"]


def test_commit_refuses_malformed_input_even_with_an_approver(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"issuer_name": "x"}')
    ledger = tmp_path / "ledger.json"
    r = json.loads(_cli([str(bad), "--ledger", str(ledger), "--commit", "--human-approved", "Tanaka"], tmp_path, tmp_path).stdout)
    assert r["decision"] == "review" and not r["recorded"] and "malformed" in r["commit"] and not ledger.exists()


def test_input_errors_exit_2_and_unparseable_input_is_a_review(tmp_path):
    p = _cli([str(tmp_path / "missing.json")], tmp_path, tmp_path)
    assert p.returncode == 2 and "not found" in p.stderr and p.stdout == ""
    assert _cli(["x.json", "--commit"], tmp_path, tmp_path).returncode == 2                     # --commit needs --ledger
    garbage = tmp_path / "garbage.json"
    garbage.write_text("this is not json")
    r = json.loads(_cli([str(garbage)], tmp_path, tmp_path).stdout)
    assert r["decision"] == "review" and r["reasons"] == ["extraction:unparseable"]


# ---- what the skill is allowed to be
FORBIDDEN_IMPORTS = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "telnetlib", "requests", "httpx", "subprocess", "ctypes", "pickle", "marshal"}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__"}


def test_scripts_import_only_the_standard_library_and_use_no_network_or_dynamic_code():
    stdlib = set(sys.stdlib_module_names)
    local = {"checks", "registry_offline"}
    for f in SCRIPTS.rglob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"), str(f))
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else ([node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 else [])
            for n in names:
                top = (n or "").split(".")[0]
                assert top in stdlib | local, f"{f.name} imports {top}"
                assert top not in FORBIDDEN_IMPORTS, f"{f.name} imports {top}"
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in FORBIDDEN_CALLS, f"{f.name} calls {node.func.id}"
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os":
                assert node.attr not in {"system", "popen", "exec", "execv", "spawn"}, f"{f.name} uses os.{node.attr}"


def test_the_only_file_written_is_the_ledger():
    writes = []
    for f in SCRIPTS.rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and (node.attr in {"write_text", "write_bytes", "unlink", "rename", "mkdir", "touch"}
                                                    or (node.attr == "replace" and isinstance(node.value, ast.Name) and node.value.id == "os")):      # (str.replace is not a write)
                writes.append((f.name, node.attr))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
                mode = node.args[1].value if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) else "r"
                assert set(str(mode)) <= set("rbt"), f"{f.name} opens a file for writing"
    assert sorted(writes) == [("duplicate.py", "replace"), ("duplicate.py", "write_text")], writes
