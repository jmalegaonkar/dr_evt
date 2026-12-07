################################################################################
#         Copyright 2023 Lawrence Livermore National Security, LLC             #
#         See the top-level LICENSE file for details.                          #
#                                                                              #
#         SPDX-License-Identifier: MIT                                         #
################################################################################

"""Reported bid value and the billed outcome of a winning placement."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    """One winning job, its platform and its charge."""

    job_id: str
    platform: str
    charge: float


def job_value(job, platform) -> float:
    """Return a job's reported value on one platform."""
    price = job.price(platform.name) or 0.0
    speed = platform.job_speed(job) if isinstance(job.bid, dict) else 1.0
    return price * job.num_nodes * job.limit_s / speed / 3600
