"""Offline registry lookup: the registration-number registry as a local file. No network.

Three formats are read, chosen by file extension:

  .csv    the NTA all-records download (適格請求書発行事業者公表システム, 全件ダウンロード), UTF-8, no header, 24 columns:
          1 registration number (T + 13 digits), 2 process (01 active, 03 expired, 04 revoked), 4 kind (2 = corporation),
          6 latest (1 = current row), 7 registered, 9 revoked on, 10 expired on, 11 address, 18 name.
          Only corporations (kind 2) and current rows (latest 1) are used, like the repository. The file is streamed once per number looked up,
          so a multi-million-row file needs no memory; the last matching row wins.
  .jsonl  one record per line with the keys reg_no, name, address, process, registered, revoked, expired.
  .json   a JSON array of the same records (or an object with the array under "records"); the format of examples/registry_example.json.

A path may be a file or a directory (every .csv, .json and .jsonl inside, sorted). Individuals' records are not read: a sole proprietor's number is
reported `registry:not_found`, so the invoice goes to review.

If you use the NTA data, its terms (Public Data License 1.0) require you to attribute the source and say the data was processed, and not to
present the result as made by the government. This script does not redistribute anything.
"""
import csv
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Record:
    reg_no: str
    name: str
    address: str
    process: str          # 01 active, 03 expired, 04 revoked
    registered: str       # ISO date or ""
    revoked: str
    expired: str


def _csv_rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            if len(row) < 19 or row[6] != "1" or row[4] != "2":
                continue
            yield Record(row[1], row[18], row[11], row[2], row[7], row[9], row[10])


def _record(r):
    try:
        return Record(r["reg_no"], r["name"], r.get("address", ""), r.get("process", ""), r.get("registered", ""), r.get("revoked", ""), r.get("expired", ""))
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"registry record is malformed (needs reg_no and name): {r!r}") from e


def _jsonl_rows(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield _record(json.loads(line))


def _json_rows(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    rows = data.get("records") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ValueError(f"registry file {path} must be a JSON array of records (or an object with 'records')")
    for r in rows:
        yield _record(r)


_READERS = {".csv": _csv_rows, ".json": _json_rows, ".jsonl": _jsonl_rows}


class OfflineRegistry:
    def __init__(self, paths):
        files = []
        for p in paths:
            p = Path(p)
            files += sorted(q for q in p.iterdir() if q.suffix.lower() in _READERS) if p.is_dir() else [p]
        if not files:
            raise ValueError("no registry files found")
        for f in files:
            if not f.is_file():
                raise ValueError(f"registry file not found: {f}")
            if f.suffix.lower() not in _READERS:
                raise ValueError(f"unsupported registry format {f.suffix!r} (use .csv, .json or .jsonl): {f}")
        self.files = files
        self._cache = {}

    def lookup(self, reg_no):
        if reg_no in self._cache:
            return self._cache[reg_no]
        found = None
        for f in self.files:
            rows = _READERS[f.suffix.lower()](f)
            try:
                for rec in rows:
                    if rec.reg_no == reg_no:
                        found = rec
            except UnicodeDecodeError as e:
                raise ValueError(f"{f} is not UTF-8 (download the UTF-8 version of the NTA file): {e}") from e
        self._cache[reg_no] = found
        return found

    def status(self, reg_no, on_date):
        """'not_found' | 'not_yet_registered' | 'valid' | 'revoked' | 'expired' on an ISO date (the invoice's date)."""
        rec = self.lookup(reg_no)
        if rec is None:
            return "not_found"
        if rec.registered and on_date < rec.registered:
            return "not_yet_registered"
        if rec.revoked and on_date >= rec.revoked:
            return "revoked"
        if rec.expired and on_date >= rec.expired:
            return "expired"
        return "valid"
