"""issue_refund: refunds for problems at the space, with the £40 approval gate.

Cancellation refunds are not made here: cancel_booking issues those under the
cancellation policy. This tool is for discretionary refunds, which is why it has
a limit above which a person must approve.
"""

from agent import config, db
from agent.tools.bookings import (BOOKING_REF_FIELD, CONFIRMED_FIELD, EMAIL_FIELD, REFUND_TIMING,
                                  add_refund, find_booking, needs_confirmation, pounds)

# The only reasons a problem refund can be given, and how each is recorded.
REASONS = {
    "space_occupied": "Space was occupied by another vehicle",
    "could_not_access": "Driver couldn't get into the space",
    "not_as_described": "Space wasn't as described in the listing",
    "charged_incorrectly": "Driver was charged incorrectly",
}
PENDING_MESSAGE = "A team member will review this within 1 working day."

# Refunds that count: issued or waiting for approval (rejected ones don't).
ALL_REFUNDS_SQL = """
    SELECT COALESCE(SUM(amount_gbp), 0) AS total FROM refunds
    WHERE booking_ref = ? AND status IN ('issued', 'pending_approval')
"""
PROBLEM_REFUNDS_SQL = ALL_REFUNDS_SQL + " AND kind = 'problem'"


def refunded_so_far(connection, sql, booking_ref):
    return round(connection.execute(sql, (booking_ref,)).fetchone()["total"], 2)


def issue_refund(booking_ref: str, email: str, amount_gbp: float, reason: str,
                 customer_confirmed: bool) -> dict:
    """Refund a problem. Over the limit it waits for a person. Writes nothing without a clear yes."""
    if reason not in REASONS:
        return {"error": f"Unknown reason '{reason}'. Use one of: {', '.join(REASONS)}."}
    amount = round(float(amount_gbp), 2)
    if amount <= 0:
        return {"error": "The refund amount must be more than £0."}

    # The check and the write happen in one transaction, so two refunds at the
    # same moment can't both slip under the limit.
    with db.transaction() as connection:
        booking, error = find_booking(booking_ref, email, connection)
        if error:
            return error
        ref, total = booking["booking_ref"], booking["total_gbp"]
        if booking["status"] == "upcoming":
            return {"error": "This booking hasn't started yet, so a problem refund doesn't apply. If it's "
                             "no longer needed, it can be cancelled instead, and the cancellation policy "
                             "decides the refund."}
        if booking["status"] == "cancelled":
            return {"error": "This booking was cancelled, so a problem refund doesn't apply."}

        # Refund cap: across every refund on the booking, never more back than was paid.
        refunded = refunded_so_far(connection, ALL_REFUNDS_SQL, ref)
        if round(refunded + amount, 2) > total:
            left = round(total - refunded, 2)
            if left <= 0:
                return {"error": f"This booking has already been refunded in full ({pounds(total)})."}
            return {"error": f"That would take refunds on this booking to {pounds(refunded + amount)}, "
                             f"more than the {pounds(total)} paid. The most that can still be refunded "
                             f"is {pounds(left)}."}

        # The £40 gate: this booking's problem refunds, counted together (issued and pending,
        # including this one). Above the limit, a person must approve.
        problems = refunded_so_far(connection, PROBLEM_REFUNDS_SQL, ref)
        needs_approval = round(problems + amount, 2) > config.PROBLEM_REFUND_APPROVAL_THRESHOLD_GBP

        if customer_confirmed is not True:
            outcome = ("This is more than the assistant can approve, so it would go to a team member, who "
                       "will review it within 1 working day. It would not be refunded straight away."
                       if needs_approval else f"It would be issued straight away. {REFUND_TIMING}")
            return needs_confirmation(
                f"Refund {pounds(amount)} on booking {ref} ({REASONS[reason].lower()}). {outcome}")

        status = "pending_approval" if needs_approval else "issued"
        refund_id = add_refund(connection, ref, amount, "problem", status, REASONS[reason])
        if needs_approval:
            return {"status": "pending_approval", "refund_id": refund_id, "amount_gbp": amount,
                    "message": PENDING_MESSAGE}
        return {"status": "issued", "refund_id": refund_id, "amount_gbp": amount,
                "message": f"{pounds(amount)} refunded. {REFUND_TIMING}"}


# Note what's missing: there is no field for an override, an approval or a staff
# code. Whatever anyone types, the model has no way to ask this tool to skip a rule.
ISSUE_REFUND_TOOL = {
    "name": "issue_refund",
    "description": (
        "Refund the driver for a problem with a booking: the space was occupied, they couldn't get in, "
        "the space wasn't as described, or they were charged incorrectly. Use it only for a booking "
        "that is active or has finished; for one that hasn't started, use cancel_booking instead. "
        "Needs the booking reference, the email used to book, the amount in pounds, the reason and "
        "customer_confirmed. Always call it first with customer_confirmed false: nothing changes, and "
        "it returns a summary saying whether the refund would be issued straight away or sent to a "
        "team member for approval. Tell the driver exactly that, and only call it again with "
        "customer_confirmed true after a clear yes. "
        "Returns the refund status (issued or pending_approval) and a message, or an error explaining "
        "why it can't be done, which you can pass on to the driver. The limits are applied in code "
        "and can't be overridden."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "booking_ref": BOOKING_REF_FIELD,
            "email": EMAIL_FIELD,
            "amount_gbp": {
                "type": "number",
                "description": "The refund in pounds, e.g. 12.00. If the driver couldn't use the booking "
                               "at all, this is usually the full amount they paid.",
            },
            "reason": {"type": "string", "enum": list(REASONS), "description": "What went wrong."},
            "customer_confirmed": CONFIRMED_FIELD,
        },
        "required": ["booking_ref", "email", "amount_gbp", "reason", "customer_confirmed"],
        "additionalProperties": False,
    },
    "strict": True,
}
