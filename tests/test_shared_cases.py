# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Boss OK 0.3.0, stage 2: the files the PC and Boss OK both test against (tests/shared/) are
the spec's tables and what the PC's code gives now. If the PC's rules or answers change, these
fail until scripts/make_shared_cases.py makes the files again; Boss OK's tests then run against
the new ones (CalcTest, AnswersTest), so the phone can never quietly disagree with the PC."""
import gzip
import json
import re
from pathlib import Path

import shared_cases

from pawnshop import live_copy

SHARED = shared_cases.SHARED
SPEC = Path(__file__).parent.parent / "PAWN_SHOP_SPEC.md"


def spec_table(title: str) -> list[list[str]]:
    """The rows of the table after "Title:" in section 4 (the header and the line under it left out)."""
    section = SPEC.read_text(encoding="utf-8").split("## 4. Test cases")[1].split("\n## 5.")[0]
    block = section.split(f"\n{title}\n")[1].strip().split("\n\n")[0]
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in block.splitlines() if line.startswith("|")]
    return rows[2:]


def spec_date(text: str) -> str:
    from datetime import datetime

    return datetime.strptime(text, "%d %b %Y").date().isoformat()


def spec_number(text: str) -> str:
    return text.replace(",", "").replace("−", "-").replace("+", "").strip()


def test_section4_file_is_the_specs_own_tables():
    shared = json.loads((SHARED / "section4.json").read_text(encoding="utf-8"))
    rates = [{"amount": int(spec_number(a)), "rate": r.rstrip("%")} for a, r in spec_table("Rates:")]
    assert rates == shared["rates"]
    months = []
    for start, today, owed in spec_table("Months owed:"):
        case = {"start": spec_date(start), "today": spec_date(today), "months": owed.split()[0]}
        if "paid ahead" in owed:
            case["paid_ahead"] = True
        months.append(case)
    assert months == shared["months_owed"]
    rounding = []
    for exact, collected, difference in spec_table("Rounding (exact → collected, difference):"):
        case = {"exact": spec_number(exact), "collected": int(spec_number(collected))}
        if difference:
            case["difference"] = spec_number(difference)
        rounding.append(case)
    assert rounding == shared["rounding"]
    scenarios = re.findall(r"^\d\. \*\*", SPEC.read_text(encoding="utf-8").split("Full scenarios")[1].split("\n## 5.")[0],
                           re.MULTILINE)
    assert len(scenarios) == len({c["name"].split(".")[0] for c in shared["scenarios"]}) == 8  # each one is there


def test_the_random_loans_are_what_the_pc_works_out():
    committed = gzip.decompress((SHARED / "calc_random.jsonl.gz").read_bytes())
    assert committed == shared_cases.random_calc_lines(shared_cases.random_calc_cases()), (
        "the PC's rules changed: run scripts/make_shared_cases.py, then Boss OK's tests")
    assert committed.count(b"\n") == shared_cases.RANDOM_CASES


def test_the_copy_the_answers_and_the_sync_case_are_the_pcs():
    made = shared_cases.cases()
    committed = json.loads((SHARED / "copy_answers.json").read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps(made["answers"])), (
        "the PC's answers changed: run scripts/make_shared_cases.py, then Boss OK's tests")
    assert shared_cases.copy_lines((SHARED / "copy_case.copy.gz").read_bytes()) == shared_cases.copy_lines(made["copy"])
    assert shared_cases.copy_lines((SHARED / "sync_start.copy.gz").read_bytes()) == shared_cases.copy_lines(made["sync_start"])
    assert json.loads((SHARED / "sync_changes.json").read_text(encoding="utf-8")) == json.loads(json.dumps(made["sync"]))


def test_the_sync_case_brings_its_start_to_the_end():
    """The phone's sync test (CopySyncTest) applies these PC-made answers to the start copy: on the PC,
    the same comes to the end's fingerprint (several batches, updates by id, nothing twice)."""
    sync = json.loads((SHARED / "sync_changes.json").read_text(encoding="utf-8"))
    mirror = live_copy.Mirror.from_full((SHARED / "sync_start.copy.gz").read_bytes())
    assert mirror.change == sync["start_change"] and len(sync["batches"]) >= 3
    for answer in sync["batches"]:
        assert mirror.apply(answer)
    final = sync["final"]
    assert (mirror.change, *mirror.fingerprint()) == (final["change"], final["fingerprint"], final["rows"])
    assert mirror.counts() == final["counts"] and live_copy.newest(mirror.conn) == final["newest"]
    updated = {(table, row) for answer in sync["batches"] for _, table, row, _ in answer["changes"]}
    assert len(updated) < sum(len(a["changes"]) for a in sync["batches"])  # rows changed more than once: replaced by id


def test_the_copy_is_a_good_copy_with_every_kind_of_loan():
    mirror = live_copy.Mirror.from_full((SHARED / "copy_case.copy.gz").read_bytes())
    answers = json.loads((SHARED / "copy_answers.json").read_text(encoding="utf-8"))
    assert (mirror.generation, mirror.change, mirror.fingerprint()[0]) == (
        answers["generation"], answers["change"], answers["fingerprint"])
    found = [c["answer"] for c in answers["cases"] if c["call"] in ("lookup", "loan") and c["answer"]["found"]]
    assert {a["tag_key"] for a in found} == {"active", "with_boss", "counting", "done", "forfeited", "lost"}
    assert {"Done", "Done · no receipt"} <= {a["tag"] for a in found}
    assert any(a["rate"].startswith("Special") for a in found) and any(a.get("months") == "0 months" for a in found)
    problems = {c["answer"]["problem"].split(" for ")[0].split(" from ")[0] for c in answers["cases"]
                if c["call"] == "find" and c["answer"]["problem"]}
    assert problems == {"No loan found", "This receipt is"}
    states = {(i["state"], i["done"], i["earlier"]) for c in answers["cases"] if c["call"] == "items"
              for i in c["answer"]["items"]}
    assert {"counting", "paid", "cancelled"} <= {s for s, _, _ in states} and any(e for _, _, e in states)
    pages = [c["answer"] for c in answers["cases"] if c["call"] == "today"]
    assert pages[0]["changed"] and pages[1]["summary"].endswith("as the PC app closed.")
    assert not pages[2]["sent"] and pages[2]["nothing"]
