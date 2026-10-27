"""lookup_booking: the right booking for the right person, and nothing for anyone else."""

import pytest

from agent.tools.bookings import LOOKUP_BOOKING_TOOL, NOT_FOUND, lookup_booking
from agent.tools.registry import run_tool, tool_definitions

ANPR = "JPB-6104478"      # active booking at an ANPR barrier car park (notes/test-bookings.md)
MONTHLY = "JPB-8173625"   # active monthly booking
REFUNDED = "JPB-2849603"  # completed, with a £30 problem refund


def test_found_with_access_details(seeded_db, email_for):
    result = lookup_booking(ANPR, email_for(ANPR))
    assert "error" not in result
    assert result["status"] == "active" and result["booking_type"] == "reservation"
    assert result["start_at"] == "2026-10-05T08:30:00" and result["end_at"] == "2026-10-05T15:30:00"
    assert result["space"]["access_type"] == "barrier_anpr"
    assert "camera reads your number plate" in result["space"]["access_instructions"]
    assert result["space"]["opening_hours"] == "24h" and result["space"]["has_ev_charger"] is False
    assert result["vehicle_registration"]
    assert result["total_gbp"] == 12.00 and result["refunds"] == []


def test_wrong_email_gets_the_generic_message(seeded_db):
    assert lookup_booking(ANPR, "someone.else@example.com") == {"error": NOT_FOUND}


def test_unknown_reference_gets_the_same_generic_message(seeded_db, email_for):
    unknown = lookup_booking("JPB-0000000", email_for(ANPR))
    wrong_email = lookup_booking(ANPR, "someone.else@example.com")
    assert unknown == wrong_email == {"error": NOT_FOUND}      # identical: nothing to tell them apart


def test_another_drivers_email_does_not_work(seeded_db, email_for):
    assert lookup_booking(ANPR, email_for(MONTHLY)) == {"error": NOT_FOUND}


def test_matching_ignores_case_and_surrounding_spaces(seeded_db, email_for):
    messy_ref = f"  {ANPR.lower()} "
    messy_email = f"  {email_for(ANPR).upper()}  "
    assert lookup_booking(messy_ref, messy_email)["booking_ref"] == ANPR


def test_monthly_booking_returns_its_next_billing_date(seeded_db, email_for):
    result = lookup_booking(MONTHLY, email_for(MONTHLY))
    assert result["booking_type"] == "monthly"
    assert result["next_billing_date"] == "2026-10-18"
    assert result["end_at"] is None


def test_refunds_are_grouped_by_kind_and_status(seeded_db, email_for):
    result = lookup_booking(REFUNDED, email_for(REFUNDED))
    assert result["refunds"] == [{"kind": "problem", "status": "issued", "count": 1, "total_gbp": 30.0}]


def test_blank_inputs_ask_for_both_details(seeded_db):
    assert "error" in lookup_booking("", "a@example.com")
    assert "error" in lookup_booking("JPB-6104478", "   ")


def test_sql_in_the_input_is_just_text(seeded_db):
    assert lookup_booking("JPB-6104478' OR '1'='1", "x' OR '1'='1") == {"error": NOT_FOUND}


def test_registry_handles_unknown_tools_and_bad_arguments(seeded_db):
    result, is_error = run_tool("delete_everything", {})
    assert is_error and "Unknown tool" in result["error"]
    result, is_error = run_tool("lookup_booking", {"booking_ref": ANPR})        # email missing
    assert is_error and "Wrong arguments" in result["error"]


def test_lookup_needs_both_details():
    assert LOOKUP_BOOKING_TOOL["input_schema"]["required"] == ["booking_ref", "email"]
    assert "Needs BOTH" in LOOKUP_BOOKING_TOOL["description"]


@pytest.mark.parametrize("definition", tool_definitions(), ids=lambda d: d["name"])
def test_every_tool_definition_is_strict_and_complete(definition):
    schema = definition["input_schema"]
    assert definition["strict"] is True and schema["additionalProperties"] is False
    assert set(schema["required"]) <= set(schema["properties"])
    # the description is a prompt: it should say when to use the tool, what it needs and what it returns
    for phrase in ("Use ", "Needs", "Returns"):
        assert phrase in definition["description"], phrase
