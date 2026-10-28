# Domain brief: JustPark support agent

> **Unofficial prototype, not affiliated with JustPark. All data is synthetic.**
> Based on **public information** about how a UK parking marketplace works, plus **George's own judgements** where marked. Nothing here is confidential or official. Policies and numbers are illustrative and invented.

## What the product is

A two-sided parking marketplace in the UK. **Drivers** book spaces (driveways, garages, car parks, spaces near stations, airports and stadiums). **Space owners** list those spaces, set prices and get paid out.

## Users and scope

| User | This week |
| --- | --- |
| **Drivers** (main focus) | Full support, including actions: look up a booking, cancel, refund, change vehicle registration. |
| **Space owners** | Help-centre answers only. Anything account-specific (payouts, listing changes) is escalated to a human. |
| Business or fleet customers, enforcement, car park operators | **Deliberately out of scope.** George's call: build a thorough agent for a few segments rather than a weak one for all. |

George's note: scope may widen later in the week. This is the starting point, not a limit.

## Booking types

1. **Hourly and daily reservations**, booked in advance.
2. **Monthly bookings** that renew each month.
3. **Drive-up, pay on arrival.**

Event, airport and EV-charging parking are treated as **variations** of these three, not separate booking types. Bookings are tied to a vehicle registration, which matters at car parks with ANPR (number-plate recognition) cameras.

## Why drivers get in touch

Starting list, **unranked** (George accepted the list but did not rank it, so no order is implied):

- Can't get in (barrier, code, ANPR)
- Space occupied or car park full
- Cancel or change a booking
- Refunds
- Wrong number plate
- Parking fines (PCNs)
- Monthly bookings
- Receipts

Possible additions from the KB plan, not yet confirmed by George: EV charger problems, can't find my booking, extending a booking.

## Tone of voice

**Friendly, clear, calm, never blaming the driver.** In practice:

- Short, plain sentences. Explain terms like ANPR if used.
- Acknowledge the frustration first, then give the next step.
- Never imply the driver made a mistake ("the plate on the booking doesn't match", not "you entered the wrong plate").
- Be clear about what the agent can and can't do. Use British spelling.

## Illustrative policy rules (invented for this prototype)

- **Reservations:** full refund if cancelled 24 hours or more before the start; 50% under 24 hours; no cancellation once started.
- **Monthly:** cancel any time. Before it starts: the first month back in full, whatever the timing. Once started: it ends at the next billing date, with no partial refund.
- **Problem refunds** (space occupied, couldn't get in, etc.): follow the access steps first, then contact support. Refunds are usually offered; larger ones are reviewed within 1 working day.
- **Refund timing:** back to the original payment method within up to 10 working days.
- **Number plates:** changeable on upcoming and active bookings, not completed ones.
- **Parking fines (PCNs):** support can provide booking evidence for an appeal but can't cancel a fine.

## When the agent hands over to a human

The driver asks for one; feels unsafe, is locked in a car park, or reports damage or injury; mentions legal action; disputes a parking fine; or the agent can't resolve the issue after two attempts or the request is out of scope.

## Illustrative policies beyond the core list

These are invented for the prototype, reviewed and approved by George on 2026-10-08. They sit on top of the core rules above and in `CLAUDE.md`. The tools built later must agree with them.

- **Owner cancels (kb-014):** the driver gets a full refund whatever the timing, and the 24-hour rule doesn't apply.
- **Partly used booking (kb-016):** if a problem meant the driver could only park for part of the booking, support can look at refunding the time they couldn't use. A refund is never more than what was paid.
- **Extending a booking (kb-012):** possible only if the space is free afterwards and the booking hasn't ended. The driver pays the difference at the space's usual price.
- **Monthly renewal (kb-017, kb-018):** renews automatically on the billing date, which is the day the booking started (the last day of the month if that day doesn't exist). Each payment covers the month ahead, at the same price unless the driver is told in advance.
- **Failed monthly payment (kb-018):** we retry after 3 days. If it fails again, the booking ends and we email the driver.
- **Cancelling a monthly booking before it starts (George, 27–28 October; kb-013):** it can be cancelled at any time before the start; it's cancelled straight away and the first month is refunded in full, booking fee included. The 24-hour rule doesn't apply (simple and generous).
- **Changing a monthly booking (kb-019):** vehicle, payment method and contact details can change. The space can't be swapped: cancel and rebook. The driver may pay for both spaces until the old booking's next billing date.
- **Several vehicles (kb-021):** a driver can save several vehicles, each booking has one vehicle, and a driver can book for someone else by entering that vehicle's plate.
- **Booking fee (kb-022, kb-016):** the fee is part of the total price and follows the cancellation policy. A full refund includes the fee, and a 50% refund is 50% of the total paid. There are no non-refundable fees.
- **VAT invoices (kb-023):** only available for bookings where VAT was charged.
- **Account credit (kb-024):** a separate balance, usually a goodwill gesture or promotion. It never replaces a refund, and refunds always go back to the original payment method.
- **Faulty EV charger (kb-026):** support looks at refunding the charging part of the booking, or more if the space couldn't be used at all.
- **Changing contact details (kb-036):** a new email or phone number must be verified. Bookings keep the email they were made with, and support looks them up using that email.
- **Owner price changes (kb-032):** a new price applies to new bookings only. Monthly bookings keep their agreed price unless the driver is told in advance.
- **Owner payouts (kb-033):** paid within 5 working days of a booking completing, calculated from the space price (the booking fee isn't taken from the owner's share).
- **Refunds and payouts (kb-033, kb-034):** a refund can reduce the owner's payout for that booking. If the refund comes after the payout, it's deducted from the next payout. For a late cancellation (under 24 hours, 50% refund), the owner receives the retained part. A driver's refund caused by faulty access details may come out of the owner's earnings.
