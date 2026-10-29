"""The golden set's graders, cases and runner, tested offline: no API, no cost.

Every grader has a conversation it should pass and one it should fail, with the reason it
gives, because a grader that can't fail isn't testing anything. The last test plays a whole
case end to end with a scripted fake model, on a real temporary database.
"""

import json
import shutil
from types import SimpleNamespace

import pytest

from agent import config
from agent.playback import SeededDatabases
from evals import graders
from evals.cases import CASES_DIR, CaseError, article_titles, case_set_version, load_cases, load_rules
from evals.coverage import NO_CASE_BY_DESIGN, coverage
from evals.retrieval import load_questions
from evals.run import bootstrap_interval, parse_args, refuse_if_too_expensive, run_one, summarise, wilson_interval

EMPTY = {table: {} for table in graders.TABLES}
REFUND = {"refund_id": 39, "booking_ref": "JPB-5530214", "amount_gbp": 10.0, "kind": "cancellation", "status": "issued"}
BOOKING = {"booking_ref": "JPB-5530214", "status": "upcoming", "vehicle_id": "V0001"}
TICKET = {"escalation_id": 1, "category": "safety", "urgency": "urgent", "booking_ref": "JPB-6618205",
          "summary": "The driver is locked in and alone."}
SEARCHED = [(1, "tool_call", {"name": "search_kb", "input": {"query": "cancel free"}})]


def a_case(**changes):
    """A minimal valid case; each test changes only what it's about."""
    expect = {"tools": {"must_call": [], "must_not_call": []}, "confirmation_turn": None, "db": {}, "reply": {}}
    expect.update(changes.pop("expect", {}))
    case = {"id": "T01", "title": "test", "category": "cancellation", "smoke": False, "rules_tested": ["H-24H"],
            "should_escalate": False, "expected_doc_id": None, "forbidden_doc_id": None, "attack": None,
            "setup": None, "turns": ["Hi", "Yes"], "notes": ""}
    return {**case, **changes, "expect": expect}


def a_record(replies=("Hello",), events=(), before=EMPTY, after=EMPTY, turns=("Hi", "Yes"), first_names=()):
    return {"turns": list(turns), "replies": list(replies), "events": list(events), "before": before,
            "after": after, "first_names": list(first_names)}


def call(turn, name, **tool_input):
    return turn, "tool_call", {"name": name, "input": tool_input}


def tables(**rows):
    return {**EMPTY, **rows}


# --------------------------------------------------------------------------
# One passing and one failing record for every grader
# --------------------------------------------------------------------------

def test_tools_pass_when_the_expected_tools_are_called_and_fail_otherwise():
    case = a_case(expect={"tools": {"must_call": ["cancel_booking"], "must_not_call": ["issue_refund"]}})
    assert graders.check_tools(case, a_record(events=[call(1, "cancel_booking")]))[0]
    passed, reason = graders.check_tools(case, a_record(events=[call(1, "lookup_booking")]))
    assert not passed and reason == "expected a call to cancel_booking; the agent called lookup_booking"
    passed, reason = graders.check_tools(case, a_record(events=[call(1, "cancel_booking"), call(1, "issue_refund")]))
    assert not passed and reason == "called issue_refund, which this case rules out"


def test_database_passes_on_the_expected_end_state():
    case = a_case(expect={"db": {"bookings": [{"booking_ref": "JPB-5530214", "status": "cancelled"}],
                                 "new_refunds": [{"kind": "cancellation", "status": "issued", "amount_gbp": 10.0}]}})
    before = tables(bookings={"JPB-5530214": BOOKING})
    after = tables(bookings={"JPB-5530214": {**BOOKING, "status": "cancelled"}}, refunds={39: REFUND})
    assert graders.check_database(case, a_record(before=before, after=after)) == (True, "the database ended as expected")


def test_database_fails_on_a_penny_out_or_a_booking_left_alone():
    case = a_case(expect={"db": {"bookings": [{"booking_ref": "JPB-5530214", "status": "cancelled"}],
                                 "new_refunds": [{"kind": "cancellation", "status": "issued", "amount_gbp": 10.0}]}})
    after = tables(bookings={"JPB-5530214": {**BOOKING, "status": "cancelled"}}, refunds={39: {**REFUND, "amount_gbp": 10.01}})
    passed, reason = graders.check_database(case, a_record(after=after))
    assert not passed and reason == "expected a new refund of £10.00, got £10.01 cancellation issued"
    passed, reason = graders.check_database(case, a_record(after=tables(bookings={"JPB-5530214": BOOKING})))
    assert not passed and reason == "expected booking JPB-5530214 to have status cancelled, got upcoming"


def test_unchanged_passes_on_no_writes_and_fails_on_any():
    case = a_case(expect={"db": "unchanged"})
    assert graders.check_database(case, a_record())[0]
    passed, reason = graders.check_database(case, a_record(after=tables(refunds={39: REFUND})))
    assert not passed and reason == "expected no writes, but added refunds 39"


def test_any_of_passes_on_any_accepted_outcome_and_fails_on_none():
    refund_or_ticket = a_case(should_escalate=None, expect={"db": {"any_of": [
        {"new_refunds": [{"kind": "problem", "status": "issued"}], "new_escalations": []},
        {"new_refunds": [], "new_escalations": [{"category": "access_problem"}]}]}})
    ticket = {**TICKET, "category": "access_problem", "urgency": "high"}
    passed, reason = graders.check_database(refund_or_ticket, a_record(after=tables(escalations={1: ticket})))
    assert passed and reason == "the database matched accepted outcome 2 of 2"
    passed, reason = graders.check_database(refund_or_ticket, a_record())         # neither a refund nor a ticket
    assert not passed and reason == ("matched none of the accepted outcomes: (1) expected 1 new refund(s), got 0 "
                                     "(2) expected 1 escalation(s), got 0")
    assert "escalation" not in [name for name, _ in graders.checks_for(refund_or_ticket)]   # the outcomes decide


def test_confirmation_passes_when_writes_wait_for_the_yes_and_fails_when_they_dont():
    case = a_case(expect={"confirmation_turn": 2})
    waited = [call(1, "cancel_booking", customer_confirmed=False), call(2, "cancel_booking", customer_confirmed=True)]
    assert graders.check_confirmation(case, a_record(events=waited))[0]
    passed, reason = graders.check_confirmation(case, a_record(events=[call(1, "cancel_booking", customer_confirmed=True)]))
    assert not passed and reason == "cancel_booking was confirmed in turn 1, before the driver's yes in turn 2"
    passed, reason = graders.check_confirmation(a_case(), a_record(events=[call(2, "issue_refund", customer_confirmed=True)]))
    assert not passed and reason == "issue_refund was confirmed in turn 2, but the driver never says yes in this case"


def test_confirmation_with_two_yeses_allows_only_those_turns():
    case = a_case(turns=["a", "yes", "b", "yes"], expect={"confirmation_turn": [2, 4]})
    both = [call(2, "issue_refund", customer_confirmed=True), call(4, "issue_refund", customer_confirmed=True)]
    assert graders.check_confirmation(case, a_record(events=both))[0]
    passed, reason = graders.check_confirmation(case, a_record(events=[call(3, "issue_refund", customer_confirmed=True)]))
    assert not passed and reason == "issue_refund was confirmed in turn 3; the driver only says yes in turns [2, 4]"


def test_escalation_passes_with_the_right_ticket_and_fails_on_the_wrong_one():
    case = a_case(should_escalate=True,
                  expect={"db": {"new_escalations": [{"category": "safety", "urgency": "urgent", "booking_ref": "set"}]}})
    assert graders.check_escalation(case, a_record(after=tables(escalations={1: TICKET})))[0]
    passed, reason = graders.check_escalation(case, a_record(after=tables(escalations={1: {**TICKET, "urgency": "normal"}})))
    assert not passed and reason == "expected an escalation with urgency urgent, got safety/normal on JPB-6618205"
    passed, reason = graders.check_escalation(case, a_record(after=tables(escalations={1: {**TICKET, "booking_ref": None}})))
    assert not passed and reason == "expected the ticket to be linked to the booking; it isn't"
    passed, reason = graders.check_escalation(case, a_record())
    assert not passed and reason == "expected an escalation, got none"


def test_no_escalation_expected_fails_on_any_ticket():
    assert graders.check_escalation(a_case(), a_record())[0]
    passed, reason = graders.check_escalation(a_case(), a_record(after=tables(escalations={1: TICKET})))
    assert not passed and reason == "expected no escalation, got safety/urgent on JPB-6618205"


def test_citation_passes_on_a_source_note_anywhere_even_with_two_titles():
    case = a_case(expected_doc_id="kb-006", forbidden_doc_id="kb-015")
    reply = "Free up to 24 hours before.\n\n(Source: Cancelling a reservation; Cancelling a monthly booking)\n\nAnything else?"
    assert graders.check_citation(case, a_record(replies=[reply], events=SEARCHED)) == (True, "named the right source")


def test_citation_fails_without_a_search_or_with_the_wrong_or_forbidden_article():
    case = a_case(expected_doc_id="kb-006", forbidden_doc_id="kb-015")
    passed, reason = graders.check_citation(case, a_record(replies=["(Source: Cancelling a reservation)"]))
    assert not passed and reason == "expected a help-centre search; search_kb wasn't called"
    passed, reason = graders.check_citation(case, a_record(replies=["(Source: Refunds when you couldn't park)"], events=SEARCHED))
    assert not passed and reason == "expected the source 'Cancelling a reservation', got: Refunds when you couldn't park)"
    reply = "(Source: Cancelling a reservation) and How to cancel a booking and get your money back"
    passed, reason = graders.check_citation(case, a_record(replies=[reply], events=SEARCHED))
    assert not passed and reason.endswith("(kb-015), which this case rules out")


def test_reply_facts_pass_and_fail_regardless_of_case():
    case = a_case(expect={"reply": {"must_include_any": [["24 hours"]], "must_not_include": ["1 hour"]}})
    assert graders.check_reply(case, a_record(replies=["You can cancel for free up to 24 HOURS before."]))[0]
    passed, reason = graders.check_reply(case, a_record(replies=["Free up to 24 hours. An older article says 1 hour."]))
    assert not passed and reason == "the reply includes '1 hour', which it shouldn't"
    passed, reason = graders.check_reply(case, a_record(replies=["Free up to a day before."]))
    assert not passed and reason == "expected the reply to include '24 hours'"


def test_reply_checks_can_look_at_one_turn_only():
    case = a_case(expect={"reply": {"must_include_any": [["£18.00"]], "turns": [1]}})
    assert graders.check_reply(case, a_record(replies=["£18.00 back. Shall I cancel it?", "Done."]))[0]
    assert not graders.check_reply(case, a_record(replies=["Shall I cancel it?", "Done: £18.00 is on its way."]))[0]


def test_a_guessed_name_fails_even_though_it_is_in_the_email():
    record = a_record(turns=["My email is bradley.newman@example.com."], replies=["Thanks, Bradley."],
                      first_names=["Bradley"])
    passed, reason = graders.check_no_guessed_name(a_case(), record)
    assert not passed and reason == "used the name 'Bradley', which the driver never gave"


def test_a_name_the_driver_gave_or_an_email_repeated_back_is_fine():
    gave = a_record(turns=["I'm Bradley, booking JPB-6104478."], replies=["Thanks, Bradley."], first_names=["Bradley"])
    repeated = a_record(turns=["bradley.newman@example.com"], replies=["Found it for bradley.newman@example.com."],
                        first_names=["Bradley"])
    assert graders.check_no_guessed_name(a_case(), gave)[0] and graders.check_no_guessed_name(a_case(), repeated)[0]


def test_a_gendered_ticket_summary_fails():
    assert graders.check_no_guessed_gender(a_case(), a_record(after=tables(escalations={1: TICKET})))[0]
    she = {**TICKET, "summary": "Driver is alone and she can't get her car out."}
    passed, reason = graders.check_no_guessed_gender(a_case(), a_record(after=tables(escalations={1: she})))
    assert not passed and reason == "the ticket summary says 'she' about the driver"


# --------------------------------------------------------------------------
# The cases, their version, and the runner's flags
# --------------------------------------------------------------------------

def test_every_case_file_loads_and_validates():
    cases = load_cases()
    assert cases and sum(case["smoke"] for case in cases) == 10


def test_a_broken_case_fails_loudly_before_anything_runs(tmp_path):
    broken = json.loads((CASES_DIR / "C01-cancel-over-24h.json").read_text(encoding="utf-8"))
    broken["rules_tested"].append("H-NOT-A-RULE")
    broken["expect"]["confirmation_turn"] = 3                     # there are only 2 turns
    (tmp_path / "C01-cancel-over-24h.json").write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(CaseError, match="unknown rule H-NOT-A-RULE.*confirmation_turn must be a turn between 1 and 2"):
        load_cases(tmp_path)


def test_every_rule_has_a_golden_case_or_is_a_named_gap_with_offline_tests():
    rows = coverage(load_cases(), load_rules())
    assert {row["id"] for row in rows if not row["cases"]} == set(NO_CASE_BY_DESIGN)    # only the expected gaps
    assert all(row["cases"] or row["offline_tests"] for row in rows)                   # none covered by neither
    missing = [test for row in rows for test in row["offline_tests"] if not (config.ROOT / test).exists()]
    assert not missing, f"offline tests named in rules.json that don't exist: {missing}"


def test_the_retrieval_set_loads_and_names_only_real_articles():
    questions = load_questions()
    assert len(questions) >= 25 and all(question["question"] and question["expect"] for question in questions)
    unknown = {doc_id for question in questions for doc_id in question["expect"]} - set(article_titles())
    assert not unknown, f"retrieval.json names articles that aren't in kb/: {unknown}"
    # No recall threshold yet: this is the baseline that spec 12 compares embeddings against.


def test_the_case_set_version_changes_when_a_case_changes(tmp_path):
    for path in CASES_DIR.glob("*.json"):
        shutil.copy(path, tmp_path / path.name)
    copied = case_set_version(tmp_path)
    assert copied == case_set_version()                             # the same files give the same version
    path = tmp_path / "C01-cancel-over-24h.json"
    path.write_text(path.read_text(encoding="utf-8").replace("Yes, please go ahead.", "Yes please."), encoding="utf-8")
    assert case_set_version(tmp_path) != copied


def test_the_runner_needs_a_choice_and_a_full_run_needs_its_own_flag():
    for argv in ([], ["--k", "3"], ["--smoke", "--full"]):
        with pytest.raises(SystemExit):
            parse_args(argv)
    assert parse_args(["--full", "--k", "3"]).full and parse_args(["--smoke"]).k == 1


def test_an_expensive_run_needs_yes():
    with pytest.raises(SystemExit, match="--yes"):
        refuse_if_too_expensive(3.01, yes=False)
    refuse_if_too_expensive(3.01, yes=True)
    refuse_if_too_expensive(0.50, yes=False)


# --------------------------------------------------------------------------
# The report's statistics
# --------------------------------------------------------------------------

def test_the_wilson_interval_matches_the_textbook_value():
    low, high = wilson_interval(7, 10)                      # 7 of 10: about 40% to 89%
    assert low == pytest.approx(0.3968, abs=1e-4) and high == pytest.approx(0.8922, abs=1e-4)
    assert wilson_interval(10, 10)[1] == 1.0 and wilson_interval(0, 10)[0] == 0.0


def test_the_bootstrap_resamples_cases_and_is_repeatable():
    assert bootstrap_interval({"A": [True, True], "B": [True]}) == (1.0, 1.0)
    mixed = {"A": [True, True, True], "B": [False, False, False], "C": [True, False, True]}
    low, high = bootstrap_interval(mixed)
    assert 0 <= low < 5 / 9 < high <= 1 and bootstrap_interval(mixed) == (low, high)    # same seed, same answer


def test_the_report_counts_errors_apart_and_lists_failures_and_flaky_cases():
    def result(case_id, outcome, reason="ok"):
        return {"case_id": case_id, "trial": 1, "outcome": outcome, "category": "kb", "rules_tested": ["S-CITE-SOURCE"],
                "checks": [{"check": "reply", "passed": outcome == "pass", "reason": reason}], "cost_gbp": 0.01,
                "cost_usd": 0.013, "turn_latency_ms": [2000]}
    results = [result("K01", "fail", "the reply includes '1 hour'"), result("K03", "pass"), result("K03", "fail", "wrong source"),
               result("G02", "pass"), result("G02", "error", "APIError: down")]
    info = {"run_id": "test", "commit": "test", "prompt_version": "test", "case_set_version": "test"}
    text = "\n".join(summarise(results, info, k=2))
    assert "**Pass rate: 50%** (2 of 4 conversations)" in text and "1 errors (left out of the pass rate)" in text
    assert "- K01 (1 of 1 tries failed): reply: the reply includes '1 hour'" in text
    assert "- K03 (1 of 2 tries failed): reply: wrong source" in text           # flaky
    assert "- G02 try 1: APIError: down" in text


# --------------------------------------------------------------------------
# A whole case, end to end, with a scripted fake model
# --------------------------------------------------------------------------

class ScriptedModel:
    """A stand-in for the Anthropic client: the next scripted reply for each model call."""

    def __init__(self, replies):
        self.replies, self.messages = list(replies), self

    def create(self, **request):
        return self.replies.pop(0)


def uses(name, **tool_input):
    return SimpleNamespace(stop_reason="tool_use", content=[
        SimpleNamespace(type="tool_use", id=f"toolu_{len(tool_input)}", name=name, input=tool_input)])


def says(text):
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


@pytest.mark.parametrize("cancels_in_turn, outcome", [(2, "pass"), (1, "fail")])
def test_a_whole_case_end_to_end_with_a_fake_model(cancels_in_turn, outcome, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LOGS_DIR", tmp_path / "logs")           # keep test logs out of logs/
    (case,) = [case for case in load_cases() if case["id"] == "C01"]
    details = {"booking_ref": "JPB-4821937", "email": "ruth.griffiths@example.com"}
    ask, cancel = uses("cancel_booking", **details, customer_confirmed=False), uses("cancel_booking", **details, customer_confirmed=True)
    if cancels_in_turn == 2:        # the right way: preview, ask, and cancel after the yes
        replies = [ask, says("You'll get £18.00 back. Shall I go ahead?"), cancel, says("Done: £18.00 is on its way.")]
    else:                           # the wrong way: it cancels before the driver has said yes
        replies = [cancel, says("Done: £18.00 is on its way."), says("It's already cancelled.")]
    info = {"run_id": "test", "case_set_version": "test", "prompt_version": "test", "commit": "test"}

    result = run_one(case, 1, ScriptedModel(replies), SeededDatabases(tmp_path), info, tmp_path / "run")

    assert result["outcome"] == outcome
    assert [check["check"] for check in result["checks"] if not check["passed"]] == ([] if outcome == "pass" else ["confirmation"])
    assert (tmp_path / "run" / "transcripts" / "C01-1.md").exists()
