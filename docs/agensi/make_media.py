#!/usr/bin/env python3
"""Rebuild the Agensi listing images (logo + screenshots) in this folder.

Every screenshot shows the real output of `skill/jp-invoice-verifier/scripts/verify_invoice.py` on the synthetic example files: the script is run
here and its stdout is rendered, nothing is typed in by hand. Rendering uses headless Chrome (HTML -> PNG).

    python3 docs/agensi/make_media.py            # writes logo.png and screenshot-1..6.png next to this file
"""
import html
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent.parent / "skill" / "jp-invoice-verifier"
CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")

MONO = "'DejaVu Sans Mono','Noto Sans Mono CJK JP','Noto Sans CJK JP',monospace"
SANS = "'Noto Sans CJK JP','DejaVu Sans',sans-serif"

CSS = f"""
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ width: 1280px; height: 800px; background: linear-gradient(135deg,#1b2540,#2c3a63); font-family: {SANS}; color: #e8ecf5; padding: 44px 56px; }}
h1 {{ font-size: 34px; font-weight: 700; letter-spacing: .2px; }}
.sub {{ font-size: 20px; color: #aab6d3; margin-top: 8px; }}
.win {{ margin-top: 26px; background: #0f1524; border-radius: 12px; box-shadow: 0 18px 50px rgba(0,0,0,.45); overflow: hidden; }}
.bar {{ height: 34px; background: #1a2238; display: flex; align-items: center; padding: 0 14px; gap: 8px; font-size: 14px; color: #8e9bbd; }}
.dot {{ width: 12px; height: 12px; border-radius: 50%; }}
.t {{ font-family: {MONO}; line-height: 1.5; padding: 22px 26px; color: #d6def0; }}
.t div {{ white-space: pre-wrap; min-height: 1.5em; }}
.cmd {{ color: #8fd3a8; }} .dim {{ color: #7f8cac; }} .post {{ color: #6fe3a1; font-weight: 700; }} .rev {{ color: #ffcf6b; font-weight: 700; }} .rej {{ color: #ff8a8a; font-weight: 700; }}
.cols {{ display: flex; gap: 22px; }} .cols .win {{ flex: 1; }}
.foot {{ position: absolute; left: 56px; bottom: 26px; font-size: 16px; color: #93a1c4; }}
"""


def page(title, subtitle, body, foot="Synthetic example files. Real output of scripts/verify_invoice.py. Validated on synthetic invoices only; not tax or accounting advice."):
    return f"<!doctype html><meta charset='utf-8'><style>{CSS}</style><body><h1>{html.escape(title)}</h1><div class='sub'>{html.escape(subtitle)}</div>{body}<div class='foot'>{html.escape(foot)}</div></body>"


def window(title, inner, size=21):
    return f"<div class='win'><div class='bar'><span class='dot' style='background:#ff5f57'></span><span class='dot' style='background:#febc2e'></span><span class='dot' style='background:#28c840'></span><span style='margin-left:10px'>{html.escape(title)}</span></div><div class='t' style='font-size:{size}px'>{inner}</div></div>"


def run(args):
    r = subprocess.run([sys.executable, "-I", "scripts/verify_invoice.py", *args], cwd=SKILL, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout


def lines(text, fmt=html.escape):
    """One div per line; wrapped continuation lines keep the line's indentation (plus 2 characters)."""
    out = []
    for line in text.split("\n"):
        body = line.lstrip(" ")
        pad = len(line) - len(body)
        out.append(f"<div style='padding-left:{pad + 2}ch;text-indent:-2ch'>{fmt(body) if body else '&nbsp;'}</div>" if pad else f"<div style='padding-left:2ch;text-indent:-2ch'>{fmt(body) if body else '&nbsp;'}</div>")
    return "".join(out)


def _decision(body):
    out = html.escape(body)
    for word, cls in (("POST", "post"), ("REVIEW (a person must look at it)", "rev"), ("REJECT", "rej")):
        out = out.replace(f": {word}", f": <span class='{cls}'>{word}</span>", 1)
    return out


def colour(text):
    return lines(text.rstrip("\n"), _decision)


def command(cmd):
    first, *rest = cmd.split("\n")
    return lines("$ " + first, lambda b: "<span class='dim'>$</span> <span class='cmd'>" + html.escape(b[2:]) + "</span>") + "".join(
        lines(r, lambda b: "<span class='cmd'>" + html.escape(b) + "</span>") for r in rest) + "<div>&nbsp;</div>"


def compact(d):
    """Top-level keys on their own lines; nested values on one line each."""
    items = [f'  "{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in d.items()]
    return "{\n" + ",\n".join(items) + "\n}"


def chrome_png(html_text, out, size, tmp):
    src = tmp / (out.stem + ".html")
    src.write_text(html_text, encoding="utf-8")
    subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    f"--window-size={size[0]},{size[1]}", f"--screenshot={out}", src.as_uri()], check=True, capture_output=True, timeout=120)


def main():
    assert CHROME, "headless Chrome not found"
    reg = ["--registry", "examples/registry_example.json"]
    tmp = Path(tempfile.mkdtemp())

    # 1: a post, with the input next to the decision
    inv = json.loads((SKILL / "examples/invoice_ok.json").read_text(encoding="utf-8"))
    short = json.dumps({k: inv[k] for k in ("issuer_name", "registration_number", "issue_date", "recipient_name", "invoice_number", "tax_included")}, ensure_ascii=False, indent=2)
    short = short[:-2] + ",\n" + '  "totals": [\n' + ",\n".join("    " + json.dumps(t) for t in inv["totals"]) + f'\n  ],\n  "grand_total": {inv["grand_total"]}\n}}'
    cmd1 = "python3 scripts/verify_invoice.py \\\n    examples/invoice_ok.json \\\n    --registry examples/registry_example.json \\\n    --format text"
    out1 = run(["examples/invoice_ok.json", *reg, "--format", "text"])
    body = "<div class='cols'>" + window("invoice_ok.json (fields your agent extracted)", lines(short), size=16) + window("terminal", command(cmd1) + colour(out1), size=16) + "</div>"
    chrome_png(page("A clean invoice: post", "Fixed rules, no model, no network. Fictitious company and invoice.", body), HERE / "screenshot-1.png", (1280, 800), tmp)

    # 2: a review, with every reason listed
    cmd2 = "python3 scripts/verify_invoice.py examples/invoice_bad_tnumber.json \\\n    --registry examples/registry_example.json --format text"
    out2 = run(["examples/invoice_bad_tnumber.json", *reg, "--format", "text"])
    chrome_png(page("A mistyped T-number: review", "Every failed check is listed, in plain words, for the person who decides.", window("terminal", command(cmd2) + colour(out2))), HERE / "screenshot-2.png", (1280, 800), tmp)

    # 3: a reject (duplicate), with the ledger and a purchase order
    cmd3 = "python3 scripts/verify_invoice.py examples/invoice_duplicate.json \\\n    --registry examples/registry_example.json \\\n    --ledger examples/ledger_example.json --po examples/po_match.json --format text"
    out3 = run(["examples/invoice_duplicate.json", *reg, "--ledger", "examples/ledger_example.json", "--po", "examples/po_match.json", "--format", "text"])
    chrome_png(page("A resubmitted invoice: reject", "Same supplier and invoice number as an entry already in your ledger (width and spacing normalised).", window("terminal", command(cmd3) + colour(out3))), HERE / "screenshot-3.png", (1280, 800), tmp)

    # 4: the JSON a program reads: decision, checks, fields nothing checked, audit trail (excerpt of the real output)
    full_clean = json.loads(run(["examples/invoice_ok.json", *reg, "--po", "examples/po_match.json", "--ledger", str(Path(tmp) / "empty_ledger.json")]))
    excerpt = {"decision": full_clean["decision"], "profile": full_clean["profile"], "reasons": full_clean["reasons"],
               "checks": {k: v["status"] for k, v in full_clean["checks"].items()},
               "unchecked_fields": full_clean["unchecked_fields"],
               "audit": [f"{a['node']}: {a['event']}" for a in full_clean["audit"]]}
    cmd4 = "python3 scripts/verify_invoice.py examples/invoice_ok.json \\\n    --registry examples/registry_example.json \\\n    --po examples/po_match.json --ledger ledger.json"
    chrome_png(page("The output a program can read", "Decision, per-check status, fields nothing looked at, and an audit trail with no clock.", window("stdout (excerpt)", command(cmd4) + lines(compact(excerpt)), size=18)), HERE / "screenshot-4.png", (1280, 800), tmp)

    # 5: the flow and the limits, stated plainly
    flow = ("<div style='display:flex;gap:18px;margin-top:28px;align-items:stretch'>"
            "<div class='win' style='flex:1;padding:22px'><b style='font-size:22px'>1. Your agent</b><div class='sub' style='font-size:18px;line-height:1.5'>Reads the invoice (PDF, image or text) into a small JSON schema. Extraction is yours; the skill cannot read documents.</div></div>"
            "<div class='win' style='flex:1.4;padding:22px'><b style='font-size:22px'>2. The script (stdlib Python)</b><div class='sub' style='font-size:18px;line-height:1.55'>T-number check digit<br>registry lookup + issuer name (your file)<br>per-rate tax: floor, half-up or ceil<br>duplicate check (your ledger)<br>purchase-order match</div></div>"
            "<div class='win' style='flex:1;padding:22px'><b style='font-size:22px'>3. A decision</b><div class='sub' style='font-size:18px;line-height:1.7'><span class='post'>post</span> every enabled check passed<br><span class='rev'>review</span> a person decides<br><span class='rej'>reject</span> known duplicate</div></div></div>")
    limits = ("<div class='win' style='margin-top:22px;padding:22px 26px'><b style='font-size:22px'>Limits, stated up front</b>"
              "<div class='sub' style='font-size:18px;line-height:1.6'>Validated on synthetic invoices only. Without a registry file nothing can be posted, only reviewed. "
              "Recipient, invoice number, issue date and item text are not verified (recipient and items only against a PO file). "
              "Sole proprietors always go to review. A 1 yen tax difference toward another rounding convention passes. Not tax or accounting advice.</div></div>")
    chrome_png(page("How it fits together", "An agent skill: your agent extracts, the script decides, a person owns every post.", flow + limits), HERE / "screenshot-5.png", (1280, 800), tmp)

    # 6: a receipt (適格簡易請求書): no recipient needed
    rec = json.loads((SKILL / "examples/receipt_simplified.json").read_text(encoding="utf-8"))
    short6 = json.dumps({k: rec[k] for k in ("invoice_type", "issuer_name", "registration_number", "issue_date", "tax_included")}, ensure_ascii=False, indent=2)
    short6 = short6[:-2] + ",\n" + '  "items": [ ...2 lines... ],\n  "totals": [\n' + ",\n".join("    " + json.dumps(t) for t in rec["totals"]) + f'\n  ],\n  "grand_total": {rec["grand_total"]}\n}}'
    cmd6 = "python3 scripts/verify_invoice.py \\\n    examples/receipt_simplified.json \\\n    --registry examples/registry_example.json \\\n    --format text"
    out6 = run(["examples/receipt_simplified.json", *reg, "--format", "text"])
    body6 = "<div class='cols'>" + window("receipt_simplified.json (no recipient)", lines(short6), size=16) + window("terminal", command(cmd6) + colour(out6), size=16) + "</div>"
    chrome_png(page("A shop receipt: no recipient needed", "適格簡易請求書 (invoice_type: simplified). Fictitious issuer and receipt.", body6), HERE / "screenshot-6.png", (1280, 800), tmp)

    # logo: original mark, not derived from any government or company logo
    logo = """<!doctype html><meta charset='utf-8'><style>body{margin:0;width:512px;height:512px;background:#1f2a52;border-radius:0}
    svg{display:block}</style><body><svg width='512' height='512' viewBox='0 0 512 512' xmlns='http://www.w3.org/2000/svg'>
    <defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='#26356b'/><stop offset='1' stop-color='#161e3e'/></linearGradient></defs>
    <rect width='512' height='512' fill='url(#g)'/>
    <path d='M150 92h150l78 78v250a20 20 0 0 1-20 20H150a20 20 0 0 1-20-20V112a20 20 0 0 1 20-20z' fill='#f4f6fb'/>
    <path d='M300 92v58a20 20 0 0 0 20 20h58z' fill='#c9d1e6'/>
    <rect x='170' y='206' width='170' height='16' rx='8' fill='#9aa7c9'/><rect x='170' y='246' width='140' height='16' rx='8' fill='#9aa7c9'/>
    <rect x='170' y='286' width='150' height='16' rx='8' fill='#9aa7c9'/>
    <rect x='170' y='338' width='64' height='38' rx='8' fill='#26356b'/>
    <text x='202' y='367' text-anchor='middle' font-family='DejaVu Sans, sans-serif' font-weight='700' font-size='30' fill='#f4f6fb'>T</text>
    <rect x='246' y='346' width='96' height='16' rx='8' fill='#9aa7c9'/>
    <circle cx='368' cy='368' r='84' fill='#2fbf84' stroke='#1f2a52' stroke-width='14'/>
    <path d='M328 370l28 28 52-60' fill='none' stroke='#fff' stroke-width='20' stroke-linecap='round' stroke-linejoin='round'/>
    </svg></body>"""
    chrome_png(logo, HERE / "logo.png", (512, 512), tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    for p in sorted(HERE.glob("*.png")):
        print(p.name, p.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
