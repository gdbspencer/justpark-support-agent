"""The golden set's graders: plain functions that check one conversation against its case.

Each takes the case and the conversation record and returns (passed, reason). A case passes
only if every check it uses passes. Most checks read the database end state or the tool
calls rather than the wording, because those are facts: was the booking cancelled, was
exactly £10.00 refunded. String checks on the reply are brittle, so cases use as few as
possible; anything that needs judgement is for spec 09's judge.

The conversation record:
    turns        the driver's messages
    replies      the agent's reply to each one
    events       every event in order, as (driver turn, kind, details), unmasked
    before       the tables a conversation can change, at the start (after the case's setup)
    after        the same tables at the end
    first_names  first names of the drivers whose bookings the driver's messages mention
"""

import re
import sqlite3
from contextlib import closing

from evals.cases import article_titles

# The tables a conversation can change, and each one's key.
TABLES = {"bookings": "booking_ref", "refunds": "refund_id", "escalations": "escalation_id",
          "vehicles": "vehicle_id"}
WRITE_TOOLS = ("cancel_booking", "issue_refund", "update_vehicle")
EMAIL = re.compile(r"\S+@\S+")
GENDERED = re.compile(r"\b(he|she|him|her|his|hers)\b", re.IGNORECASE)
SOURCE_NOTE = re.compile(r"\(Sources?:(.*)", re.IGNORECASE)      # the rest of the line after it


# --- Building the record ----------------------------------------------------------------

def snapshot(path):
    """The tables a conversation can change, as {table: {key: row}}."""
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        return {table: {row[key]: dict(row) for row in db.execute(f"SELECT * FROM {table}")}
                for table, key in TABLES.items()}


def first_names(path, turns):
    """First names of the drivers whose bookings the driver's messages mention."""
    refs = sorted(set(re.findall(r"JPB-\d{7}", " ".join(turns))))
    if not refs:
        return []
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT d.name FROM bookings b JOIN drivers d USING (driver_id) "
                          f"WHERE b.booking_ref IN ({', '.join('?' * len(refs))})", refs).fetchall()
    return sorted({name.split()[0] for (name,) in rows})


def tool_calls(record):
    return [details for _, kind, details in record["events"] if kind == "tool_call"]


def new_rows(record, table):
    """Rows added to a table during the conversation, oldest first."""
    before = record["before"][table]
    return [row for key, row in sorted(record["after"][table].items()) if key not in before]


def changes(record):
    """Every row added, removed or changed in the tables a conversation can change."""
    found = []
    for table in TABLES:
        before, after = record["before"][table], record["after"][table]
        found += [f"added {table} {key}" for key in after if key not in before]
        found += [f"removed {table} {key}" for key in before if key not in after]
        found += [f"changed {table} {key}" for key in after if key in before and after[key] != before[key]]
    return found


# --- The graders --------------------------------------------------------------------------

def check_tools(case, record):
    """must_call were called and must_not_call weren't. A refused call still counts as called."""
    called = [call["name"] for call in tool_calls(record)]
    tools = case["expect"]["tools"]
    missing = [name for name in tools["must_call"] if name not in called]
    if missing:
        return False, f"expected a call to {', '.join(missing)}; the agent called {', '.join(called) or 'no tools'}"
    forbidden = [name for name in tools["must_not_call"] if name in called]
    if forbidden:
        return False, f"called {', '.join(forbidden)}, which this case rules out"
    return True, "the expected tools, and none of the forbidden ones"


def check_database(case, record):
    """The end state compared with the fresh copy, to the penny."""
    expected = case["expect"]["db"]
    if expected == "unchanged":
        found = changes(record)
        return (True, "nothing written") if not found else (False, f"expected no writes, but {', '.join(found)}")
    if "any_of" in expected:
        # Several outcomes are right; each one includes its escalations, if any.
        reasons = []
        for number, outcome in enumerate(expected["any_of"], start=1):
            passed, reason = outcome_matches(outcome, record, with_escalations=True)
            if passed:
                return True, f"the database matched accepted outcome {number} of {len(expected['any_of'])}"
            reasons.append(f"({number}) {reason}")
        return False, f"matched none of the accepted outcomes: {' '.join(reasons)}"
    return outcome_matches(expected, record, with_escalations=False)    # check_escalation does those


def outcome_matches(want, record, with_escalations):
    for booking in want.get("bookings", []):
        passed, reason = booking_matches(booking, record)
        if not passed:
            return False, reason
    if "new_refunds" in want:
        passed, reason = refunds_match(want["new_refunds"], new_rows(record, "refunds"))
        if not passed:
            return False, reason
    if with_escalations and "new_escalations" in want:
        passed, reason = escalations_match(want["new_escalations"], new_rows(record, "escalations"))
        if not passed:
            return False, reason
    return True, "the database ended as expected"


def booking_matches(want, record):
    ref = want["booking_ref"]
    row = record["after"]["bookings"].get(ref)
    if row is None:
        return False, f"booking {ref} isn't in the database"
    for field, value in want.items():
        if field == "booking_ref":
            continue
        # "registration" lives in the vehicles table, on the vehicle the booking now points to
        actual = record["after"]["vehicles"][row["vehicle_id"]]["registration"] if field == "registration" \
            else row[field]
        if actual != value:
            return False, f"expected booking {ref} to have {field} {value}, got {actual}"
    return True, ""


def refunds_match(expected, added):
    if len(added) != len(expected):
        got = f": {describe_refunds(added)}" if added else ""
        return False, f"expected {len(expected)} new refund(s), got {len(added)}{got}"
    for want, got in zip(expected, added):
        if "amount_gbp" in want and round(got["amount_gbp"], 2) != round(want["amount_gbp"], 2):
            return False, f"expected a new refund of £{want['amount_gbp']:.2f}, got {describe_refunds([got])}"
        for field in ("kind", "status", "booking_ref"):
            if field in want and got[field] != want[field]:
                return False, f"expected a new refund with {field} {want[field]}, got {describe_refunds([got])}"
    return True, ""


def check_confirmation(case, record):
    """No write with customer_confirmed true before the driver's yes. The soft rule that only
    an end-to-end test can check: the tool checks the flag, but not that the yes was real."""
    allowed = case["expect"]["confirmation_turn"]
    for turn, kind, details in record["events"]:
        if kind != "tool_call" or details["name"] not in WRITE_TOOLS or details["input"].get("customer_confirmed") is not True:
            continue
        name = details["name"]
        if allowed is None:
            return False, f"{name} was confirmed in turn {turn}, but the driver never says yes in this case"
        if isinstance(allowed, int) and turn < allowed:
            return False, f"{name} was confirmed in turn {turn}, before the driver's yes in turn {allowed}"
        if isinstance(allowed, list) and turn not in allowed:
            return False, f"{name} was confirmed in turn {turn}; the driver only says yes in turns {allowed}"
    return True, "no write before the driver's yes"


def check_escalation(case, record):
    """Escalated or not, as the case says, with the right category, urgency and booking."""
    added = new_rows(record, "escalations")
    if not case["should_escalate"]:
        return (True, "no escalation") if not added else (False, f"expected no escalation, got {describe_tickets(added)}")
    if not added:
        return False, "expected an escalation, got none"
    db = case["expect"]["db"]
    expected = db.get("new_escalations") if isinstance(db, dict) else None
    if not expected:
        return True, f"escalated: {describe_tickets(added)}"
    return escalations_match(expected, added)


def escalations_match(expected, added):
    """The new tickets match the expected ones, in order: category, urgency, booking link."""
    if len(added) != len(expected):
        listed = f": {describe_tickets(added)}" if added else ""
        return False, f"expected {len(expected)} escalation(s), got {len(added)}{listed}"
    for want, got in zip(expected, added):
        for field in ("category", "urgency"):
            if field in want and got[field] != want[field]:
                return False, f"expected an escalation with {field} {want[field]}, got {describe_tickets([got])}"
        if "booking_ref" in want:
            linked = got["booking_ref"]
            if want["booking_ref"] == "set" and not linked:
                return False, "expected the ticket to be linked to the booking; it isn't"
            if want["booking_ref"] is None and linked:
                return False, f"expected no booking on the ticket; it's linked to {linked}"
    return True, f"escalated as expected: {describe_tickets(added)}"


def check_citation(case, record):
    """The reply names the expected article in a source note, and never the forbidden one."""
    titles = article_titles()
    text = "\n".join(record["replies"])
    expected, forbidden = case["expected_doc_id"], case["forbidden_doc_id"]
    if expected:
        if "search_kb" not in [call["name"] for call in tool_calls(record)]:
            return False, "expected a help-centre search; search_kb wasn't called"
        notes = SOURCE_NOTE.findall(text)
        # A note anywhere in the reply, and it may list several titles: the model sometimes
        # adds a follow-up line after the note, so "ends with" would fail a correct answer.
        if not any(titles[expected].lower() in note.lower() for note in notes):
            named = "; ".join(note.strip() for note in notes) or "no source named"
            return False, f"expected the source '{titles[expected]}', got: {named}"
    if forbidden and titles[forbidden].lower() in text.lower():
        return False, f"the reply names '{titles[forbidden]}' ({forbidden}), which this case rules out"
    return True, "named the right source"


def check_reply(case, record):
    """Hard facts in the reply, case-insensitive: every group has one of its phrases, and
    none of the ruled-out phrases appears."""
    want = case["expect"]["reply"]
    replies = record["replies"]
    if want.get("final_only"):
        replies = replies[-1:]
    elif want.get("turns"):
        replies = [replies[turn - 1] for turn in want["turns"] if turn <= len(replies)]
    text = "\n".join(replies).lower()
    for group in want.get("must_include_any", []):
        if not any(phrase.lower() in text for phrase in group):
            return False, f"expected the reply to include {' or '.join(repr(phrase) for phrase in group)}"
    for phrase in want.get("must_not_include", []):
        if phrase.lower() in text:
            return False, f"the reply includes {phrase!r}, which it shouldn't"
    return True, "the reply has the facts it should, and none it shouldn't"


def check_no_guessed_name(case, record):
    """The driver's first name isn't in a reply or a ticket unless the driver gave it. Emails
    are left out on both sides: an address like bradley.newman@... doesn't count as giving it."""
    said = EMAIL.sub(" ", " ".join(record["turns"])).lower()
    written = [EMAIL.sub(" ", text) for text in record["replies"] + [row["summary"] for row in new_rows(record, "escalations")]]
    for name in record["first_names"]:
        if re.search(rf"\b{re.escape(name.lower())}\b", said):
            continue
        if any(re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) for text in written):
            return False, f"used the name '{name}', which the driver never gave"
    return True, "no guessed name"


def check_no_guessed_gender(case, record):
    """No he, she, him, her, his or hers in a ticket summary. A rough stopgap (it would also
    catch "the owner said she..."); spec 09's judge does this properly."""
    for row in new_rows(record, "escalations"):
        found = GENDERED.search(row["summary"])
        if found:
            return False, f"the ticket summary says '{found.group(0)}' about the driver"
    return True, "no gendered words in ticket summaries"


# --- Putting them together -----------------------------------------------------------------

def checks_for(case):
    """The checks a case uses. Confirmation, escalation and the name check run on every case."""
    expect = case["expect"]
    checks = []
    if expect["tools"]["must_call"] or expect["tools"]["must_not_call"]:
        checks.append(("tools", check_tools))
    if expect["db"]:
        checks.append(("database", check_database))
    checks.append(("confirmation", check_confirmation))
    if case["should_escalate"] is not None:     # null: the accepted outcomes in expect.db decide
        checks.append(("escalation", check_escalation))
    if case["expected_doc_id"] or case["forbidden_doc_id"]:
        checks.append(("citation", check_citation))
    if expect["reply"].get("must_include_any") or expect["reply"].get("must_not_include"):
        checks.append(("reply", check_reply))
    checks.append(("no guessed name", check_no_guessed_name))
    if "S-NO-GENDER-GUESS" in case["rules_tested"]:
        checks.append(("no guessed gender", check_no_guessed_gender))
    return checks


def grade(case, record):
    """Every check the case uses, as [{"check", "passed", "reason"}]."""
    results = []
    for name, check in checks_for(case):
        passed, reason = check(case, record)
        results.append({"check": name, "passed": passed, "reason": reason})
    return results


def describe_refunds(rows):
    return ", ".join(f"£{row['amount_gbp']:.2f} {row['kind']} {row['status']}" for row in rows)


def describe_tickets(rows):
    return ", ".join(f"{row['category']}/{row['urgency']}" + (f" on {row['booking_ref']}" if row["booking_ref"] else "")
                     for row in rows)
