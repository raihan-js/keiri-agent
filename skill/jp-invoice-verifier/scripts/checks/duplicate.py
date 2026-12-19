"""The duplicate check and the local ledger it reads.

Key (same as the keiri-agent ledger): the supplier registration number (normalised to T + 13 digits) and the invoice number (NFKC, all whitespace
removed). Both must be non-empty. The first entry in insertion order with the same key and a different ledger id is the duplicate. The ledger id is
the invoice id; recording the same id twice does nothing (idempotent).

The ledger is a JSON file at a path the caller names; this module reads and writes only that path (writes go through `<path>.tmp` and a rename).
"""
import json
import os
import re
from pathlib import Path

from .normalize import nfkc
from .tnumber import normalize_registration_number

FORMAT_VERSION = 1


def _number(v):
    return re.sub(r"\s+", "", nfkc(v or ""))


class Ledger:
    def __init__(self, entries=()):
        self._rows = {}
        self._order = []
        for e in entries:
            self._add(e["invoice_id"], dict(e))

    def _add(self, key, record):
        self._rows[key] = record
        self._order.append(key)

    def find_duplicate(self, supplier_reg_no, invoice_number, exclude_key=None):
        reg, num = normalize_registration_number(supplier_reg_no), _number(invoice_number)
        if not reg or not num:
            return None
        for key in self._order:
            r = self._rows[key]
            if key != exclude_key and normalize_registration_number(r.get("supplier_reg_no")) == reg and _number(r.get("invoice_number")) == num:
                return key
        return None

    def post(self, key, record):
        """Record an invoice. Idempotent on `key`: an existing entry is left as it is."""
        if key not in self._rows:
            self._add(key, dict(record))
        return key

    def entries(self):
        return [dict(self._rows[k], invoice_id=k) for k in self._order]

    def __len__(self):
        return len(self._order)

    # ---- the one file this skill may write ----
    @classmethod
    def load(cls, path):
        """Read a ledger file. A missing file is an empty ledger; a malformed one raises ValueError (never silently treated as empty)."""
        p = Path(path)
        if not p.exists():
            return cls()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ValueError(f"ledger {path} is not readable JSON: {e}") from e
        rows = data.get("entries") if isinstance(data, dict) else data
        if not isinstance(rows, list) or not all(isinstance(r, dict) and isinstance(r.get("invoice_id"), str) for r in rows):
            raise ValueError(f"ledger {path} must be a list of entries (or an object with 'entries'), each with an 'invoice_id'")
        return cls(rows)

    def save(self, path):
        p = Path(path)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps({"version": FORMAT_VERSION, "entries": self.entries()}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, p)
