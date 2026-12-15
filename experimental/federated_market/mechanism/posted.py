################################################################################
#         Copyright 2023 Lawrence Livermore National Security, LLC             #
#         See the top-level LICENSE file for details.                          #
#                                                                              #
#         SPDX-License-Identifier: MIT                                         #
################################################################################

"""Posted prices: first come, first served, at each platform's price."""

from .base import TOLERANCE, Decision, Mechanism, leftover_fill, offers


class PostedPrice(Mechanism):
    """Place jobs in batch order, each where its bid covers the price and its surplus
    is largest, and charge the posted cost; then fill the nodes left over.

    Equal surpluses go to the platform listed first. Bids under every price take the
    leftover nodes as pay what you bid would, and pay their bid.
    """

    name = "posted"

    def decide(self, jobs, platforms, free_nodes) -> list[Decision]:
        """Return posted-price decisions in batch order."""
        jobs = list(jobs)
        left = dict(free_nodes)
        placed = {}
        for index, job in enumerate(jobs):
            covered = {
                name: value - cost
                for name, (cost, value) in offers(job, platforms, left).items()
                if value + TOLERANCE >= cost
            }
            if covered:
                name = max(covered, key=covered.get)
                left[name] -= job.num_nodes
                placed[index] = Decision(job.job_id, name, platforms[name].cost(job))
        placed.update(
            leftover_fill(jobs, platforms, left, set(placed), lambda *offer: offer[2])
        )
        return [placed[index] for index in range(len(jobs)) if index in placed]
