"""Policy rules shared by the seed script and the agent's tools.

One copy of each rule, so the seeded data and the tools can never disagree.
No third-party imports: the running agent shouldn't need the seed's libraries.
Illustrative policies for this prototype, not JustPark's real terms.
"""

from datetime import timedelta

from agent import config


def cancellation_fraction(lead):
    """How much of the total comes back when a reservation is cancelled `lead` before it starts.

    FREE_CANCELLATION_HOURS (24) or more ahead: all of it. Less than that: half.
    (A booking that has already started can't be cancelled at all; the tool checks that.)
    """
    return 1.0 if lead >= timedelta(hours=config.FREE_CANCELLATION_HOURS) else 0.5
