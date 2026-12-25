"""Fixed-stage matching rules and Clarke pivot bills."""

from math import fsum


def greedy_bid_matching(bids):
    """Take the highest free job-site edge; None marks an ineligible bid.

    Equal rates use row (FIFO) order, then column (platform) order.
    """
    edges = sorted(
        (-rate, i, k)
        for i, row in enumerate(bids)
        for k, rate in enumerate(row)
        if rate is not None
    )
    winners, assigned_jobs, assigned_sites = [], set(), set()
    for _, i, k in edges:
        if i in assigned_jobs or k in assigned_sites:
            continue
        winners.append((i, k))
        assigned_jobs.add(i)
        assigned_sites.add(k)
    return winners


def match_stage(scores, site_count, guaranteed):
    """Maximize the frozen scores with one job per site and zero-value deferral columns."""
    from scipy.optimize import linear_sum_assignment

    if not scores:
        return []
    rows, columns = linear_sum_assignment(scores, maximize=True)
    winners = [
        (row, col) for row, col in zip(rows, columns, strict=True) if col < site_count
    ]
    if guaranteed and not winners:
        # When the optional optimum is empty, one best edge is optimal among
        # nonempty matches. Each row has a compatible site in this service mode.
        winners.append(
            max(
                ((i, k) for i in range(len(scores)) for k in range(site_count)),
                key=lambda edge: scores[edge[0]][edge[1]],
            )
        )
    return winners


def pivot_charge(scores, winners, job_index, site_count, guaranteed, site_cost):
    """Charge site cost plus the loss imposed on other jobs in this frozen stage."""
    remaining = scores[:job_index] + scores[job_index + 1 :]
    alternative = match_stage(remaining, site_count, guaranteed)
    # Subtracting two rounded totals can erase a small displacement when
    # another job has a large score on both assignments.
    terms = [remaining[row][col] for row, col in alternative]
    terms.extend(-scores[row][col] for row, col in winners if row != job_index)
    return fsum([site_cost, *terms])
