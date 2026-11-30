"""Deterministic two-source reconciliation (for example ledger versus bank statement).

Usage: python -B scripts/reconcile.py LEDGER_CSV BANK_CSV

Read-only: reads the two CSV paths (which must sit inside the working directory) and
prints one JSON document to stdout. All money maths uses Decimal. Cell text is data: it is
never evaluated, never executed, and is only echoed back truncated and control-stripped.
Thresholds, regexes and keyword lists live in data/patterns.json. Exit 0 = result printed,
exit 2 = guard failure (message on stderr, nothing on stdout).
"""
import bisect
import csv
import difflib
import hashlib
import io
import itertools
import json
import re
import sys
from datetime import date, timedelta
from decimal import Decimal, localcontext
from pathlib import Path

VERSION = "0.1.0"
CONFIG_PATH = Path(__file__).resolve().parent.parent / "data" / "patterns.json"
SIDES = ("ledger", "bank")


class GuardError(Exception):
    """Input failed a fail-closed check."""


def load_config():
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def decode_bytes(data, max_bytes):
    if not data or not data.strip():
        raise GuardError("input is empty")
    if len(data) > max_bytes:
        raise GuardError("input exceeds %d bytes" % max_bytes)
    if b"\x00" in data:
        raise GuardError("input looks binary")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise GuardError("input is not valid UTF-8")


def clean(text, limit):
    """Strip control and format characters, then truncate, for echoing untrusted text."""
    kept = "".join(ch if ch.isprintable() else " " for ch in text)
    kept = re.sub(r"\s+", " ", kept).strip()
    return kept[:limit]


def fmt(amount):
    return format(amount, "f")


def norm_desc(text):
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def similarity(a, b):
    na, nb = norm_desc(a), norm_desc(b)
    if not na or not nb:
        return 0.0
    return round(difflib.SequenceMatcher(None, na, nb).ratio(), 4)


def digit_signature(amount):
    """Sorted digits of the normalized absolute amount, so 12.50 and 21.5 compare equal."""
    return "".join(sorted(re.sub(r"\D", "", format(abs(amount).normalize(), "f"))))


def date_slice(rows, dates, center, days):
    """Rows (sorted by date) whose date is within days of center."""
    lo = bisect.bisect_left(dates, center - timedelta(days=days))
    hi = bisect.bisect_right(dates, center + timedelta(days=days))
    return rows[lo:hi]


def find_column(header, aliases):
    lowered = [h.strip().lower() for h in header]
    for alias in aliases:
        if alias in lowered:
            return lowered.index(alias)
    return None


def parse_amount(raw, cfg):
    fm = cfg["formats"]
    text = raw.strip()
    if re.match(fm["amount_regex"], text):
        return Decimal(text.replace(",", ""))
    if re.match(fm["amount_paren_regex"], text):
        return -Decimal(text[1:-1].replace(",", ""))
    return None


def parse_date(raw, cfg):
    m = re.match(cfg["formats"]["date_regex"], raw.strip())
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_side(text, side, cfg):
    """Return (rows, rejected, flags). Never aborts on a bad row; aborts on a bad header."""
    lim = cfg["limits"]
    try:
        return _parse_side(text, side, cfg, lim)
    except csv.Error as exc:
        raise GuardError("%s file is not valid CSV: %s" % (side, clean(str(exc), 80)))


def _parse_side(text, side, cfg, lim):
    reader = csv.reader(io.StringIO(text.lstrip(chr(0xFEFF))))
    header = None
    rows, rejected, flags = [], [], []
    idx = {}
    for record in reader:
        if not record:
            continue
        if header is None:
            header = record
            for key, aliases in cfg["columns"].items():
                idx[key] = find_column(header, aliases)
            missing = [k for k in ("date", "amount", "description") if idx[k] is None]
            if missing:
                raise GuardError("%s file lacks required column(s): %s" % (side, ", ".join(missing)))
            continue
        line = reader.line_num
        if len(rows) + len(rejected) >= lim["max_rows_per_side"]:
            raise GuardError("%s file exceeds %d rows" % (side, lim["max_rows_per_side"]))
        if len(record) != len(header):
            rejected.append({"source": side, "line": line, "reason": "wrong field count"})
            continue
        desc_raw = record[idx["description"]]
        for cell in record:
            if re.match(cfg["formula_prefix_regex"], cell) and parse_amount(cell, cfg) is None:
                flags.append({"type": "formula_like_cell", "source": side, "line": line,
                              "evidence": clean(cell, lim["evidence_max_chars"])})
                break
        hit = None
        for cell in record:
            if any(re.search(p, cell, re.I) for p in cfg["injection_regexes"]):
                hit = cell
                break
        if hit is not None:
            flags.append({"type": "injection_text", "source": side, "line": line,
                          "evidence": clean(hit, lim["evidence_max_chars"])})
        amount = parse_amount(record[idx["amount"]], cfg)
        when = parse_date(record[idx["date"]], cfg)
        if amount is None or when is None:
            why = "invalid amount" if amount is None else "invalid date"
            rejected.append({"source": side, "line": line, "reason": why})
            continue
        ref = clean(record[idx["ref"]], 40) if idx["ref"] is not None else ""
        rows.append({"source": side, "line": line, "ref": ref, "date": when, "amount": amount,
                     "desc": clean(desc_raw, lim["evidence_max_chars"]), "used": False})
    if header is None:
        raise GuardError("%s file has no header row" % side)
    return rows, rejected, flags


def order_key(row):
    return (row["date"], row["amount"], row["line"])


def gap(a, b):
    return abs((a["date"] - b["date"]).days)


def brief(row):
    return {"source": row["source"], "line": row["line"], "ref": row["ref"],
            "date": row["date"].isoformat(), "amount": fmt(row["amount"]),
            "description": row["desc"]}


class Matcher:
    def __init__(self, ledger, bank, cfg):
        self.cfg = cfg
        self.th = cfg["thresholds"]
        self.rows = {"ledger": ledger, "bank": bank}
        self.sorted_rows = {s: sorted(self.rows[s], key=order_key) for s in SIDES}
        self.matches = []
        self.log = []
        self.gaps = []

    def free(self, side):
        return [r for r in self.sorted_rows[side] if not r["used"]]

    def record(self, name, ledger_rows, bank_rows, ambiguous=False, sim=None):
        for r in ledger_rows + bank_rows:
            r["used"] = True
        lsum = sum((r["amount"] for r in ledger_rows), Decimal(0))
        bsum = sum((r["amount"] for r in bank_rows), Decimal(0))
        conf = self.cfg["confidence"]["ambiguous" if ambiguous else name]
        gaps = [gap(a, b) for a in ledger_rows for b in bank_rows]
        self.matches.append({
            "id": "M%03d" % (len(self.matches) + 1), "pass": name, "confidence": conf,
            "ambiguous": ambiguous,
            "ledger_lines": sorted(r["line"] for r in ledger_rows),
            "bank_lines": sorted(r["line"] for r in bank_rows),
            "ledger_amount": fmt(lsum), "bank_amount": fmt(bsum), "variance": fmt(lsum - bsum),
            "max_date_gap_days": max(gaps) if gaps else 0, "similarity": sim})

    def one_to_one(self, name, accept, same_amount=False):
        """accept(l, b) returns a sort key tuple or None. Best candidate wins, ties flag ambiguity."""
        before = len(self.matches)
        bank_free = self.free("bank")
        buckets = {}
        for b in bank_free:
            buckets.setdefault(b["amount"], []).append(b)
        for l in self.free("ledger"):
            scored = []
            for b in (buckets.get(l["amount"], []) if same_amount else bank_free):
                if b["used"]:
                    continue
                key = accept(l, b)
                if key is not None:
                    scored.append((key, b))
            if not scored:
                continue
            scored.sort(key=lambda kb: (kb[0], kb[1]["line"]))
            ambiguous = len(scored) > 1 and scored[0][0] == scored[1][0]
            best = scored[0][1]
            self.record(name, [l], [best], ambiguous, similarity(l["desc"], best["desc"]))
        self.log.append({"pass": name, "new_matches": len(self.matches) - before})

    def run_one_to_one_passes(self):
        w = self.th["date_window_days"]
        tol = Decimal(self.th["fuzzy_amount_tolerance"])
        sim_min = self.th["fuzzy_min_similarity"]
        fz_w = self.th["fuzzy_date_window_days"]

        def exact(l, b):
            if l["amount"] == b["amount"] and l["date"] == b["date"]:
                return (-int(bool(l["ref"]) and l["ref"] == b["ref"]), -similarity(l["desc"], b["desc"]))
            return None

        def tolerant(l, b):
            if l["amount"] == b["amount"] and gap(l, b) <= w:
                return (gap(l, b), -similarity(l["desc"], b["desc"]))
            return None

        def fuzzy(l, b):
            if abs(l["amount"] - b["amount"]) <= tol and gap(l, b) <= fz_w:
                s = similarity(l["desc"], b["desc"])
                if s >= sim_min:
                    return (-s, gap(l, b))
            return None

        self.one_to_one("exact", exact, True)
        self.one_to_one("tolerant", tolerant, True)
        pairs = len(self.free("ledger")) * len(self.free("bank"))
        if pairs > self.cfg["limits"]["max_fuzzy_pairs"]:
            self.gaps.append("fuzzy pass skipped: %d candidate pairs exceeds the limit" % pairs)
            self.log.append({"pass": "fuzzy", "new_matches": 0, "skipped": True})
        else:
            self.one_to_one("fuzzy", fuzzy)

    def group_pass(self, name, single_side):
        """single_side holds the lone row; the other side supplies 2..max_group_size rows."""
        other = "bank" if single_side == "ledger" else "ledger"
        before = len(self.matches)
        singles = self.free(single_side)
        if len(singles) > self.cfg["limits"]["max_group_search_rows"]:
            self.gaps.append("%s skipped: too many unmatched rows to search" % name)
            self.log.append({"pass": name, "new_matches": 0, "skipped": True})
            return
        pool = self.sorted_rows[other]
        pool_dates = [r["date"] for r in pool]
        for s in singles:
            window = date_slice(pool, pool_dates, s["date"], self.th["group_date_window_days"])
            cands = [r for r in window if not r["used"]
                     and (r["amount"] > 0) == (s["amount"] > 0) and abs(r["amount"]) < abs(s["amount"])]
            cands = cands[: self.th["max_group_candidates"]]
            found = []
            for size in range(2, self.th["max_group_size"] + 1):
                for combo in itertools.combinations(cands, size):
                    if sum((r["amount"] for r in combo), Decimal(0)) == s["amount"]:
                        found.append(list(combo))
                        if len(found) > 1:
                            break
                if len(found) > 1:
                    break
            if found:
                combo = found[0]
                if single_side == "ledger":
                    self.record(name, [s], combo, len(found) > 1)
                else:
                    self.record(name, combo, [s], len(found) > 1)
        self.log.append({"pass": name, "new_matches": len(self.matches) - before})

    def classify_unmatched(self):
        th, cfg, lim = self.th, self.cfg, self.cfg["limits"]
        timing_max = th["timing_max_days"]
        fee_max = Decimal(th["fee_max_amount"])
        out = []
        first_line = {}
        for s in SIDES:
            for r in self.sorted_rows[s]:
                key = (s, r["date"], r["amount"], norm_desc(r["desc"]))
                first_line[key] = min(first_line.get(key, r["line"]), r["line"])
        truncated = {"pool": 0, "similarity": 0}
        for side in SIDES:
            opp = "bank" if side == "ledger" else "ledger"
            pool = self.free(opp)
            pool_dates = [o["date"] for o in pool]
            for r in self.free(side):
                category, counterpart, note = None, None, ""
                twin = first_line[(side, r["date"], r["amount"], norm_desc(r["desc"]))]
                if side == "bank" and abs(r["amount"]) <= fee_max and re.search(cfg["fee_regex"], r["desc"], re.I):
                    category = "bank_fee"
                elif twin < r["line"]:
                    category, note = "possible_duplicate", "repeats line %d" % twin
                else:
                    near = date_slice(pool, pool_dates, r["date"], timing_max)
                    if len(near) > lim["max_pool_candidates"]:
                        near = near[: lim["max_pool_candidates"]]
                        truncated["pool"] += 1
                    sig = digit_signature(r["amount"])
                    for o in near:
                        if (o["amount"] > 0) == (r["amount"] > 0) and o["amount"] != r["amount"] \
                                and digit_signature(o["amount"]) == sig:
                            category, counterpart = "possible_transposition", o
                            break
                    if category is None:
                        same = sorted((o for o in near if o["amount"] == r["amount"]),
                                      key=lambda o: (gap(r, o), o["line"]))
                        if same:
                            category, counterpart = "timing_difference", same[0]
                    if category is None:
                        cands = [o for o in near if (o["amount"] > 0) == (r["amount"] > 0)]
                        if len(cands) > lim["max_similarity_candidates"]:
                            cands = cands[: lim["max_similarity_candidates"]]
                            truncated["similarity"] += 1
                        sims = sorted(((similarity(r["desc"], o["desc"]), o) for o in cands),
                                      key=lambda so: (-so[0], so[1]["line"]))
                        if sims and sims[0][0] >= th["amount_difference_min_similarity"]:
                            category, counterpart = "amount_difference", sims[0][1]
                    if category is None:
                        category = "missing_in_bank" if side == "ledger" else "missing_in_ledger"
                item = {"category": category, "item": brief(r), "note": note,
                        "counterpart": brief(counterpart) if counterpart else None,
                        "confidence": "high" if category in ("bank_fee", "missing_in_bank", "missing_in_ledger") else "medium"}
                if counterpart is not None:
                    item["delta"] = fmt(r["amount"] - counterpart["amount"])
                    item["date_gap_days"] = gap(r, counterpart)
                out.append(item)
        if truncated["pool"]:
            self.gaps.append("counterpart search capped at %d rows for %d item(s)" % (lim["max_pool_candidates"], truncated["pool"]))
        if truncated["similarity"]:
            self.gaps.append("description search capped at %d rows for %d item(s)" % (lim["max_similarity_candidates"], truncated["similarity"]))
        return out


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def reconcile_texts(ledger_text, bank_text, cfg=None):
    cfg = cfg or load_config()
    with localcontext() as ctx:
        ctx.prec = 60  # amounts are limited to 19 digits, so sums of 20000 rows stay exact
        result = _reconcile(ledger_text, bank_text, cfg)
    if not result["summary"]["arithmetic_check"]["passes"]:
        raise GuardError("arithmetic check failed: result is not trustworthy")
    return result


def _reconcile(ledger_text, bank_text, cfg):
    parsed = {}
    for side, text in (("ledger", ledger_text), ("bank", bank_text)):
        parsed[side] = parse_side(text, side, cfg)
        if not parsed[side][0]:
            raise GuardError("%s file has no valid rows" % side)
    m = Matcher(parsed["ledger"][0], parsed["bank"][0], cfg)
    m.run_one_to_one_passes()
    m.group_pass("many_to_one", "bank")
    m.group_pass("one_to_many", "ledger")
    unmatched = m.classify_unmatched()
    totals = {s: sum((r["amount"] for r in m.rows[s]), Decimal(0)) for s in SIDES}
    un_total = {s: sum((r["amount"] for r in m.free(s)), Decimal(0)) for s in SIDES}
    variance = sum((Decimal(x["variance"]) for x in m.matches), Decimal(0))
    difference = totals["ledger"] - totals["bank"]
    explained = un_total["ledger"] - un_total["bank"] + variance
    by_cat = {}
    for u in unmatched:
        by_cat[u["category"]] = by_cat.get(u["category"], 0) + 1
    rejected = parsed["ledger"][1] + parsed["bank"][1]
    return {
        "tool": {"name": "reconcile.py", "version": VERSION, "config_schema": cfg["schema_version"]},
        "inputs": {s: {"sha256": sha(t), "valid_rows": len(parsed[s][0]), "rejected_rows": len(parsed[s][1]),
                       "total": fmt(totals[s])} for s, t in (("ledger", ledger_text), ("bank", bank_text))},
        "summary": {
            "difference_ledger_minus_bank": fmt(difference),
            "matched_groups": len(m.matches),
            "matched_variance": fmt(variance),
            "unmatched_ledger": len(m.free("ledger")), "unmatched_bank": len(m.free("bank")),
            "unmatched_ledger_total": fmt(un_total["ledger"]), "unmatched_bank_total": fmt(un_total["bank"]),
            "unmatched_by_category": dict(sorted(by_cat.items())),
            "arithmetic_check": {"explained_difference": fmt(explained), "passes": explained == difference}},
        "matches": m.matches, "unmatched": unmatched, "rejected": rejected,
        "flags": parsed["ledger"][2] + parsed["bank"][2],
        "gaps": m.gaps, "decision_log": m.log}


def guard_path(arg, cfg):
    path = Path(arg)
    if not path.exists():
        raise GuardError("path does not exist: %s" % clean(arg, 80))
    resolved = path.resolve()
    if not resolved.is_file():
        raise GuardError("not a file: %s" % clean(arg, 80))
    cwd = Path.cwd().resolve()
    if cwd != resolved and cwd not in resolved.parents:
        raise GuardError("path is outside the working directory: %s" % clean(arg, 80))
    return decode_bytes(resolved.read_bytes(), cfg["limits"]["max_bytes"])


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("ERROR: usage: reconcile.py LEDGER_CSV BANK_CSV\n")
        return 2
    try:
        cfg = load_config()
        texts = [guard_path(a, cfg) for a in argv]
        result = reconcile_texts(texts[0], texts[1], cfg)
    except GuardError as exc:
        sys.stderr.write("ERROR: %s\n" % exc)
        return 2
    sys.stdout.write(json.dumps(result, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
