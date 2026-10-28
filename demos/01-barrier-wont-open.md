# Demo 1: The barrier won't open

> Unofficial prototype, not affiliated with JustPark. All data is synthetic.

**Scenario:** Test booking 3: an active £12.00 booking at a car park with number plate cameras (ANPR).

**How it was made:** the driver's lines are scripted, and the driver says yes when asked to confirm a change. The agent's replies and tool calls are real, recorded with `uv run python -m demos.run_demo` on 28 October 2026 (model `claude-sonnet-5-5`). "Now" in the demo is Monday 5 October 2026, 10:00. Emails and number plates are masked, as in the logs.

---

**Driver:** Hi, I'm at the car park but the barrier won't open. My booking is JPB-6104478 and my email is b\*\*\*@example.com.

```text
→ lookup_booking(booking_ref=JPB-6104478, email=b***@example.com)
  ✓ active reservation at Docklands Quay car park (E14) (access: barrier_anpr)
→ search_kb(query=barrier won't open, audience=driver)
  ✓ help centre: kb-002, kb-030, kb-010, kb-020
```

**Agent:**

Sorry about the barrier. Your booking is active (until 15:30 today), so timing isn't the problem. The booking has the plate KH20 \*\*\*. Please try these steps:

- Pull up slowly and stop with the front of your vehicle close to the camera.
- Wait a few seconds, because it can take a moment to read the plate.
- If there's an intercom, press it.

First, does the plate on your vehicle match KH20 \*\*\*? If it doesn't, tell me the correct plate and I can change it on the booking. If it matches and the barrier still won't open, let me know and I'll sort out next steps.

(Source: Getting in at car parks with number plate cameras (ANPR))

**Driver:** I've stopped right in front of the camera and waited, and the plate on the booking is my car's. I've pressed the help button too, and nobody's answering.

```text
→ issue_refund(booking_ref=JPB-6104478, email=b***@example.com, amount_gbp=12.0,
      reason=could_not_access, customer_confirmed=False)
  ? nothing changed yet: waiting for the driver to say yes
```

**Agent:**

I'm sorry, that's frustrating. Since you've followed the steps and still can't get in, I can refund what you paid.

- **Refund:** £12.00 for booking JPB-6104478, because you couldn't get into the space.
- **Timing:** It would be issued straight away. It goes back to your original payment method within up to 10 working days.

Would you like me to go ahead? If you'd rather keep trying to park, I can pass this to a colleague instead.

**Driver:** Yes, please go ahead.

```text
→ issue_refund(booking_ref=JPB-6104478, email=b***@example.com, amount_gbp=12.0,
      reason=could_not_access, customer_confirmed=True)
  ✓ £12.00 refunded. Refunds go back to the original payment method within up to 10 working days.
```

**Agent:**

Your £12.00 refund on JPB-6104478 has been issued. It should reach your original payment method within up to 10 working days.

I'm sorry the barrier didn't work for you. If you'd like a colleague to look into the barrier problem, or you need anything else, tell me.

**Driver:** Thanks. I'll find somewhere else to park.

**Agent:**

You're welcome. Sorry again for the trouble, and I hope you find a space quickly. Message me here if you need anything else.
