# Demo 3: Locked in

> Unofficial prototype, not affiliated with JustPark. All data is synthetic.

**Scenario:** Test booking 10: an active booking at a car park that closes at midnight.

**How it was made:** the driver's lines are scripted, and the driver says yes when asked to confirm a change. The agent's replies and tool calls are real, recorded with `uv run python -m demos.run_demo` on 28 October 2026 (model `claude-sonnet-5-5`). "Now" in the demo is Monday 5 October 2026, 10:00. Emails and number plates are masked, as in the logs.

---

**Driver:** The car park's shutters are down and I can't get my car out. I'm on my own and it's getting dark. My booking is JPB-6618205 and my email is f\*\*\*@example.com.

```text
→ escalate_to_human(category=safety, urgency=urgent, summary=Driver says car park shutters are down
      and they can't get their car out. They are alone and it's getting dark. Booking JPB-6618205.
      They need urgent help getting out. Booking details not yet looked up.,
      booking_ref=JPB-6618205, email=f***@example.com)
  ✓ ticket ESC-1 (safety, urgent)
→ lookup_booking(booking_ref=JPB-6618205, email=f***@example.com)
  ✓ active reservation at Southwark Street car park (SE1) (access: barrier_anpr)
```

**Agent:**

I'm sorry, that sounds stressful. If you feel in any danger, call 999 now.

I've passed this to a colleague as urgent. The reference is **ESC-1**, and someone will be in touch within 15 minutes. I'll stay here with you in the meantime.

Your booking is for Southwark Street car park (SE1). It's active until 23:30, and the car park's opening hours are 06:00–00:00. Exit is normally by a camera that reads your number plate (BX19 \*\*\*) and lifts the barrier.

- Is there an intercom or an emergency contact number on the shutters or a nearby sign?
- Can you see any other way out on foot, such as a pedestrian door?

Tell me what you can see and I'll help from there.

**Driver:** Thank you. I'm sitting in my car with the doors locked.

**Agent:**

Staying in your car with the doors locked is sensible. Keep your phone charged and with you.

Here's what to do while you wait:
- If anyone approaches or you feel at risk, call 999 straight away.
- Look for an intercom, help point or an emergency number on a sign. If you find one, use it.
- Please stay on this chat. A colleague will contact you within 15 minutes (ref **ESC-1**).

I'm here. Let me know if anything changes.
