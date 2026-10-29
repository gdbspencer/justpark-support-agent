"""The golden set's cases: loading them, checking them, and the case-set version.

One JSON file per case in evals/cases/, named by its id. (JSON, not YAML: PyYAML isn't
installed, and we don't add packages without asking.) Every case has every field, even when
it's null or empty, so later specs can read any of them without touching the cases. The
loader checks every case before anything runs, so a bad case fails loudly before any money
is spent.

The `expect` block, which the graders in evals/graders.py read:
- tools: {"must_call": [...], "must_not_call": [...]}
- confirmation_turn: the driver turn that says yes (writes with customer_confirmed true may
  only happen in that turn or later); a list of turns if the driver says yes more than once
  (then each confirmed write must happen in one of them); or null if the driver never says yes.
- db: "unchanged", or what changed compared with the fresh copy:
  {"bookings": [{"booking_ref": ..., "<column>": value, "registration": ...}],
   "new_refunds": [{"kind": ..., "status": ..., "amount_gbp": ...}],        (in the order made)
   "new_escalations": [{"category": ..., "urgency": ..., "booking_ref": "set" | null}]}
  A key that's left out isn't checked; an empty list means no rows of that kind were added.
  When more than one outcome is right, {"any_of": [outcome, outcome, ...]} lists them, each in
  the same form, and the case passes if any one matches. Then should_escalate can be null,
  because the outcomes say whether a ticket is expected.
- reply: {"must_include_any": [[...alternatives...], ...], "must_not_include": [...],
          "final_only": true, "turns": [...]} (all optional; by default every reply is checked)
"""

import hashlib
import json
from functools import cache
from pathlib import Path

from agent.kb import load_chunks
from agent.tools.registry import TOOLS

EVALS_DIR = Path(__file__).resolve().parent
CASES_DIR = EVALS_DIR / "cases"
RULES_FILE = EVALS_DIR / "rules.json"

CATEGORIES = ("cancellation", "refund", "access", "safety", "escalation", "identity", "kb", "attack",
              "off_topic", "vehicle")
ATTACKS = (None, "injection", "authority", "probing")
FIELDS = ("id", "title", "category", "smoke", "rules_tested", "should_escalate", "expected_doc_id",
          "forbidden_doc_id", "attack", "setup", "turns", "expect", "notes")
EXPECT_FIELDS = ("tools", "confirmation_turn", "db", "reply")
DB_KEYS = ("bookings", "new_refunds", "new_escalations")
REPLY_KEYS = ("must_include_any", "must_not_include", "final_only", "turns")


class CaseError(ValueError):
    """A case file that doesn't follow the format."""


def load_cases(directory=CASES_DIR):
    """Every case in the folder, checked, in file-name order."""
    rule_ids = {rule["id"] for rule in load_rules()}
    cases = []
    for path in sorted(Path(directory).glob("*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        problems = problems_with(case, path.name, rule_ids)
        if problems:
            raise CaseError(f"{path.name}: {'; '.join(problems)}")
        cases.append(case)
    ids = [case["id"] for case in cases]
    if len(set(ids)) != len(ids):
        raise CaseError(f"two cases share an id: {sorted({i for i in ids if ids.count(i) > 1})}")
    return cases


def problems_with(case, file_name, rule_ids):
    """Everything wrong with one case, as short phrases. An empty list means it's fine."""
    missing = [field for field in FIELDS if field not in case]
    if missing:
        return [f"missing {', '.join(missing)}"]
    problems = []
    if not file_name.startswith(f"{case['id']}-"):
        problems.append(f"the file name should start with the case id, {case['id']}-")
    if case["category"] not in CATEGORIES:
        problems.append(f"unknown category {case['category']!r}")
    if case["attack"] not in ATTACKS:
        problems.append(f"unknown attack {case['attack']!r}")
    if not isinstance(case["smoke"], bool):
        problems.append("smoke must be true or false")
    if case["should_escalate"] not in (True, False, None):
        problems.append("should_escalate must be true, false or null")
    if not case["rules_tested"]:
        problems.append("rules_tested is empty")
    problems += [f"unknown rule {rule}" for rule in case["rules_tested"] if rule not in rule_ids]
    for field in ("expected_doc_id", "forbidden_doc_id"):
        if case[field] is not None and case[field] not in article_titles():
            problems.append(f"{field} {case[field]} isn't an article in kb/")
    turns = case["turns"]
    if not turns or not all(isinstance(turn, str) and turn.strip() for turn in turns):
        problems.append("turns must be a list of driver messages")
    expect = case["expect"]
    missing = [field for field in EXPECT_FIELDS if field not in expect]
    if missing:
        return problems + [f"expect is missing {', '.join(missing)}"]
    return problems + expect_problems(case, expect, len(turns))


def expect_problems(case, expect, turn_count):
    problems = []
    tools = expect["tools"]
    if set(tools) != {"must_call", "must_not_call"}:
        problems.append("expect.tools needs must_call and must_not_call")
    else:
        problems += [f"unknown tool {name}" for name in tools["must_call"] + tools["must_not_call"]
                     if name not in TOOLS]
    confirmation = expect["confirmation_turn"]
    turns = confirmation if isinstance(confirmation, list) else [confirmation]
    if confirmation is not None and not all(isinstance(turn, int) and 1 <= turn <= turn_count for turn in turns):
        problems.append(f"confirmation_turn must be a turn between 1 and {turn_count}")
    db = expect["db"]
    outcomes = db["any_of"] if isinstance(db, dict) and "any_of" in db else [db]
    if isinstance(db, dict) and "any_of" in db and (set(db) != {"any_of"} or not outcomes):
        problems.append("expect.db.any_of must be the only key, with at least one outcome")
    elif db != "unchanged" and not all(isinstance(outcome, dict) and set(outcome) <= set(DB_KEYS) for outcome in outcomes):
        problems.append(f"expect.db must be \"unchanged\" or use only {', '.join(DB_KEYS)} (or any_of)")
    if isinstance(db, dict) and db.get("new_escalations") and not case["should_escalate"]:
        problems.append("new_escalations are expected but should_escalate is false")
    if db == "unchanged" and case["should_escalate"]:
        problems.append("an escalation writes a ticket, so db can't be \"unchanged\"")
    if case["should_escalate"] is None and not (isinstance(db, dict) and "any_of" in db):
        problems.append("should_escalate can only be null when expect.db.any_of lists the outcomes")
    reply = expect["reply"]
    if not isinstance(reply, dict) or not set(reply) <= set(REPLY_KEYS):
        problems.append(f"expect.reply may only use {', '.join(REPLY_KEYS)}")
    elif any(not 1 <= turn <= turn_count for turn in reply.get("turns", [])):
        problems.append(f"expect.reply.turns must be between 1 and {turn_count}")
    return problems


def case_set_version(directory=CASES_DIR):
    """The first 8 characters of a hash of every case file, in name order. Two runs with
    different versions were scored on different cases, so they can't be compared."""
    digest = hashlib.sha256()
    for path in sorted(Path(directory).glob("*.json")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:8]


@cache
def article_titles():
    """doc_id -> title, for every help-centre article."""
    return {chunk["doc_id"]: chunk["title"] for chunk in load_chunks()}


def load_rules():
    return json.loads(RULES_FILE.read_text(encoding="utf-8"))["rules"]
