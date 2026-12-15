################################################################################
#         Copyright 2023 Lawrence Livermore National Security, LLC             #
#         See the top-level LICENSE file for details.                          #
#                                                                              #
#         SPDX-License-Identifier: MIT                                         #
################################################################################

"""The persona rules that turn a user into a single bid or a bid per platform."""

import hashlib
import math
from dataclasses import dataclass

PERSONAS = ("sticker", "tier", "value", "whale")
# The bargain rule's personas: only bargain users bid under a platform's price.
BARGAIN_PERSONAS = PERSONAS + ("bargain",)


def generator(seed: int, source: str, key: str):
    """Return the deterministic random generator for one key of one source."""
    import numpy

    digest = hashlib.sha256(f"{seed}:{source}:{key}".encode()).digest()[:8]
    return numpy.random.default_rng(int.from_bytes(digest, "big"))


def _persona(draw: float, bargain: bool = False) -> str:
    """Return the persona that a uniform draw picks, under the bargain rule's mix if
    `bargain`."""
    shares = (0.40, 0.70, 0.85, 0.90) if bargain else (0.45, 0.80, 0.95, 1.0)
    names = BARGAIN_PERSONAS if bargain else PERSONAS
    return next((name for name, upper in zip(names, shares) if draw < upper), names[-1])


@dataclass(frozen=True)
class Terms:
    """A job's bid terms: its user's persona and heavy flag, its urgency and value."""

    persona: str
    heavy: bool
    urgent: bool
    value: float

    def multiple(self, persona: str | None = None) -> float:
        """Return the multiple a persona bids for this job, the user's by default."""
        persona = persona or self.persona
        if persona == "sticker":
            return 1.0
        if persona == "tier":
            return 4.0 if self.urgent and self.heavy else 2.0 if self.urgent else 1.0
        if persona == "value":
            return self.value
        return 10.0


def terms(
    seed: int, source: str, user: str | None, job_rng, bargain: bool = False
) -> Terms:
    """Draw a job's bid terms after its hardware draw; with `bargain`, from the bargain
    rule's mix, and a value multiple of at least 1."""
    # The job's own draws keep fixed places in its stream, whatever the persona.
    urgent = job_rng.random() < 0.2
    value = float(job_rng.lognormal(math.log(3.0), 0.5))
    if bargain:
        value = max(1.0, value)
    # A job without a user is its own user: its user draws follow in its stream.
    user_rng = job_rng if user is None else generator(seed, source, user)
    persona = _persona(user_rng.random(), bargain)
    heavy = user_rng.random() < 0.2
    return Terms(persona, heavy, urgent, value)


def single_bid(job_terms: Terms, level: float) -> float:
    """Return one bid per reference node-hour: a price level times the multiple."""
    return round(level * job_terms.multiple(), 4)


def multi_bid(seed, source, owner, job_terms: Terms, prices) -> dict[str, float]:
    """Return a bid on each platform, a multiple of that platform's own price."""
    bids = {}
    for name, price in prices.items():
        rng = generator(seed, source, f"{owner}@{name}")
        # Half the time a platform takes the user's own persona, else one of its own.
        own, draw = rng.random() < 0.5, rng.random()
        persona = job_terms.persona if own else _persona(draw)
        preference = math.exp(rng.normal(0.0, 0.3))
        bids[name] = round(price * job_terms.multiple(persona) * preference, 4)
    return bids


def bargain_bid(seed, source, owner, job_key, job_terms: Terms, prices):
    """Return a bid on each platform under the bargain rule.

    A user keeps one persona on every platform, and a preference for each platform that
    only raises its bid, so it bids at least the price. A bargain user bids 0.5 to 0.9
    of each price instead, drawn for each job and platform.
    """
    bids = {}
    for name, price in prices.items():
        if job_terms.persona == "bargain":
            rng = generator(seed, source, f"{job_key}@{name}")
            bids[name] = round(price * rng.uniform(0.5, 0.9), 4)
        else:
            rng = generator(seed, source, f"{owner}@{name}")
            preference = math.exp(abs(rng.normal(0.0, 0.3)))
            bids[name] = round(price * job_terms.multiple() * preference, 4)
    return bids
