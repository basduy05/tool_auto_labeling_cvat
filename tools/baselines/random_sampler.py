"""Uniform image sampling: stable across input ordering, never reads annotation content."""
import random


def sample_random(candidates, budget, seed, excluded=()):
    candidates, excluded = list(candidates), set(excluded)
    if len(candidates) != len(set(candidates)) or any(not isinstance(s, str) or not s for s in candidates):
        raise ValueError("Candidate IDs must be unique nonempty strings")
    available = sorted(set(candidates) - excluded)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 0 < budget <= len(available):
        raise ValueError("Budget must be positive and not exceed the unlabeled pool")
    return random.Random(seed).sample(available, budget)
