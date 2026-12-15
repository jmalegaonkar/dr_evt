################################################################################
#         Copyright 2023 Lawrence Livermore National Security, LLC             #
#         See the top-level LICENSE file for details.                          #
#                                                                              #
#         SPDX-License-Identifier: MIT                                         #
################################################################################

"""Mechanisms: the interface, the auctions, and RegretFormer's training and regret."""

from .base import Decision, Mechanism, candidates, offers
from .firstfit import FirstFit
from .firstprice import FirstPrice
from .posted import PostedPrice
from .regret import grid_regret, refined_regret
from .regretformer import RegretFormer
from .training import train_regretformer
from .vcg import Affine, Vcg

MECHANISMS = {
    "vcg": Vcg,
    "firstprice": FirstPrice,
    "firstfit": FirstFit,
    "posted": PostedPrice,
    "regretformer": RegretFormer,
}

__all__ = [
    "Affine",
    "Decision",
    "FirstFit",
    "FirstPrice",
    "MECHANISMS",
    "Mechanism",
    "PostedPrice",
    "RegretFormer",
    "Vcg",
    "candidates",
    "grid_regret",
    "offers",
    "refined_regret",
    "train_regretformer",
]
