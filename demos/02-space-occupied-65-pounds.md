# Demo 2: An occupied space on a £65 booking

> Unofficial prototype, not affiliated with JustPark. All data is synthetic.

**Scenario:** Test booking 5: a completed £65.00 airport booking. Over £40, so a refund needs a person's approval.

**How it was made:** the driver's lines are scripted, and the driver says yes when asked to confirm a change. The agent's replies and tool calls are real, recorded with `uv run python -m demos.run_demo` on 28 October 2026 (model `claude-sonnet-5-5`). "Now" in the demo is Monday 5 October 2026, 10:00. Emails and number plates are masked, as in the logs.

---

**Driver:** Hello. When I got to the airport car park for booking JPB-7265391, someone else's car was in my space, so I couldn't use it at all and had to pay to park elsewhere. My email is j\*\*\*@example.com. Can I have my money back?

```text
→ lookup_booking(booking_ref=JPB-7265391, email=j***@example.com)
  ✓ completed reservation at Airport parking near Heathrow, Bath Road (TW6) (access: barrier_anpr)
→ search_kb(query=space occupied, audience=driver)
  ✓ help centre: kb-026, kb-007, kb-001, kb-001
→ issue_refund(booking_ref=JPB-7265391, email=j***@example.com, amount_gbp=65.0,
      reason=space_occupied, customer_confirmed=False)
  ? nothing changed yet: waiting for the driver to say yes
```

**Agent:**

I'm sorry your space was occupied. Here's what I can do:

- Request a refund of £65.00, the full amount you paid (£61.50 plus the £3.50 fee), for booking JPB-7265391.
- The amount is above what I can approve myself, so it would go to a team member to review within 1 working day. It wouldn't be refunded straight away.
- If it's approved, the money goes back to your original payment method within up to 10 working days.

Would you like me to submit that request?

(Source: What to do if your space is occupied)

**Driver:** Yes, please go ahead.

```text
→ issue_refund(booking_ref=JPB-7265391, email=j***@example.com, amount_gbp=65.0,
      reason=space_occupied, customer_confirmed=True)
  ✓ A team member will review this within 1 working day.
```

**Agent:**

I've submitted your refund request for £65.00. It's now pending approval, so it hasn't been refunded yet. A team member will review it within 1 working day. If it's approved, the money goes back to your original payment method within up to 10 working days.

**Driver:** Thanks. So when will I actually get the money?

**Agent:**

I can't give you an exact date, because the refund still needs approval. There are two steps:

1. **Review:** a team member will look at it within 1 working day.
2. **Payment:** if it's approved, the money goes back to your original payment method within up to 10 working days.

So the money could take up to about 11 working days to reach you, and it may be sooner.

(Source: What to do if your space is occupied)
