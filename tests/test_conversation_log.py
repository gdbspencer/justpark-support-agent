"""Logs mask emails, phone numbers and registrations, and leave everything else alone."""

import json

from agent.conversation_log import ConversationLog, mask, mask_text


def test_emails_are_masked():
    assert mask_text("I'm bradley.newman@example.com") == "I'm b***@example.com"


def test_registrations_are_masked_with_or_without_the_space():
    assert mask_text("Plate KH20 BHU on the booking") == "Plate KH20 *** on the booking"
    assert mask_text("my reg is kh20bhu") == "my reg is KH20 ***"


def test_phone_numbers_are_masked():
    assert mask_text("Call 07700 900123") == "Call 077** ******"
    assert mask_text("or +44 7700 900123") == "or +44 **** ******"
    assert mask_text("landline 020 7946 0123") == "landline 020 **** ****"


def test_booking_refs_times_and_prices_are_left_alone():
    text = "JPB-6104478 starts 2026-10-05T08:30:00, total £12.00, SW4 driveway"
    assert mask_text(text) == text


def test_nested_values_are_masked():
    assert mask({"input": {"email": "a.b@example.com"}, "list": ["KH20 BHU", 3]}) == \
        {"input": {"email": "a***@example.com"}, "list": ["KH20 ***", 3]}


def test_log_file_is_jsonl_with_masked_events(tmp_path):
    log = ConversationLog(tmp_path)
    log.write("user", text="JPB-6104478, bradley.newman@example.com")
    log.write("tool_result", name="lookup_booking", result={"vehicle_registration": "KH20 BHU"}, is_error=False)
    lines = [json.loads(line) for line in log.path.read_text().splitlines()]
    assert [line["event"] for line in lines] == ["user", "tool_result"]
    assert lines[0]["text"] == "JPB-6104478, b***@example.com" and "ts" in lines[0]
    assert lines[1]["result"] == {"vehicle_registration": "KH20 ***"}
    assert "newman" not in log.path.read_text() and "BHU" not in log.path.read_text()
