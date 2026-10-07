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
- **Monthly:** cancel any time; ends at the next billing date; no partial refund.
- **Problem refunds** (space occupied, couldn't get in, etc.): follow the access steps first, then contact support. Refunds are usually offered; larger ones are reviewed within 1 working day.
- **Refund timing:** back to the original payment method within up to 10 working days.
- **Number plates:** changeable on upcoming and active bookings, not completed ones.
- **Parking fines (PCNs):** support can provide booking evidence for an appeal but can't cancel a fine.

## When the agent hands over to a human

The driver asks for one; feels unsafe, is locked in a car park, or reports damage or injury; mentions legal action; disputes a parking fine; or the agent can't resolve the issue after two attempts or the request is out of scope.
