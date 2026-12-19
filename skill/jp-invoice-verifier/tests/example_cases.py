"""The example runs: invoice file, arguments, committed expected output. Run this file to rewrite the expected files after a deliberate change:

    python tests/example_cases.py
"""
import json
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
REG = ["--registry", "registry_example.json"]
# name -> (invoice, extra arguments; "{ledger}" is replaced by a fresh ledger path, so the run starts with an empty ledger)
CASES = {
    "ok": ("invoice_ok.json", REG),
    "bad_tnumber": ("invoice_bad_tnumber.json", REG),
    "bad_tax": ("invoice_bad_tax.json", REG),
    "duplicate": ("invoice_duplicate.json", REG + ["--ledger", "ledger_example.json", "--po", "po_match.json"]),
    "po_match": ("invoice_ok.json", REG + ["--po", "po_match.json", "--ledger", "{ledger}"]),
    "no_registry": ("invoice_ok.json", []),
    "receipt": ("receipt_simplified.json", REG),
}

# Runs the script with every way out of the process blocked, so a run that needs the network fails loudly instead of quietly succeeding.
OFFLINE_RUNNER = """
import runpy, socket, sys
def _deny(*a, **k): raise RuntimeError("network access attempted")
socket.socket.connect = _deny
socket.socket.connect_ex = _deny
socket.create_connection = _deny
socket.getaddrinfo = _deny
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def run_case(name, skill_dir, ledger_path):
    invoice, extra = CASES[name]
    args = [a.replace("{ledger}", str(ledger_path)) for a in extra]
    p = subprocess.run([sys.executable, "-I", "-c", OFFLINE_RUNNER, str(Path(skill_dir) / "scripts" / "verify_invoice.py"), invoice, *args],
                       cwd=Path(skill_dir) / "examples", capture_output=True, text=True, encoding="utf-8", env={"PATH": ""})
    return p


if __name__ == "__main__":
    import tempfile
    for n in CASES:
        with tempfile.TemporaryDirectory() as t:
            p = run_case(n, SKILL, Path(t) / "ledger.json")
            assert p.returncode == 0, p.stderr
            (SKILL / "examples" / f"expected_{n}.json").write_text(json.dumps(json.loads(p.stdout), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print("wrote", n)
