#!/usr/bin/env python3
"""Reference voter — the behavioural spec the HLS IP must match.

Not the production path (that is PL). This exists so `voter` in HLS has exact
expected outputs to pass cosim against, and so the testbench table can be built
and reasoned about in something readable.

Inputs per frame: for each channel, whether it is present, its top-1 and the
logit it assigned to each candidate class. Pairs involving C are compared on the
label only, because C runs a smaller model and its logits are not comparable
with A, B or D.

Pair bits, low to high: A-B, A-C, A-D, B-C, B-D, C-D.
States: 0 OK, 1 DEGRADED, 2 SAFE_STOP.
"""

from dataclasses import dataclass, field

CHANNELS = ("A", "B", "C", "D")
PAIRS = ("AB", "AC", "AD", "BC", "BD", "CD")
OK, DEGRADED, SAFE_STOP = 0, 1, 2

MODE_MINIMUM = {"1oo2-same-gpu": 2, "1oo2-a-b": 2, "2oo3-a-b-c": 3, "2oo4": 4}
MODES = tuple(MODE_MINIMUM)


class VoterError(ValueError):
    pass


@dataclass
class Input:
    present: bool = True
    top1: int = 0
    logits: dict = field(default_factory=dict)     # class -> value
    late: bool = False                              # missed the deadline


def _pair_agrees(i, j, a, b, taus):
    if a.top1 != b.top1:
        return False
    if "C" in (i, j):
        return True                                # label-only pair
    key = "".join(sorted((i, j)))
    ta = a.logits.get(b.top1)
    tb = b.logits.get(a.top1)
    if ta is None or tb is None:
        return False                               # not in both top-5s
    return abs(ta - tb) <= taus.get(key, 0.0)


def decide(chans, mode, taus=None, order=None):
    """chans: dict of channel -> Input. Returns (state, agree_mask, suspect, present_mask)."""
    if mode not in MODE_MINIMUM:
        raise VoterError("unknown mode %r" % mode)
    taus = taus or {}
    order = order or CHANNELS

    present = {c: bool(chans[c].present) and not chans[c].late for c in order}
    present_mask = sum(1 << order.index(c) for c in order if present[c])

    mask = 0
    for b, pair in enumerate(PAIRS):
        i, j = pair[0], pair[1]
        if present.get(i) and present.get(j) and _pair_agrees(i, j, chans[i], chans[j], taus):
            mask |= 1 << b

    live = [c for c in order if present[c]]
    if len(live) < MODE_MINIMUM[mode]:
        return SAFE_STOP, mask, 0, present_mask

    # majority top-1 over present channels
    counts = {}
    for c in live:
        counts[chans[c].top1] = counts.get(chans[c].top1, 0) + 1
    best = max(counts.values())
    winners = [cls for cls, n in counts.items() if n == best]
    if len(winners) != 1:
        return SAFE_STOP, mask, 0, present_mask

    top = winners[0]
    outvoted = [c for c in live if chans[c].top1 != top]

    if not outvoted:
        return OK, mask, 0, present_mask
    if len(outvoted) == 1:
        # first channel index that outvoted, as the spec's single suspect field
        return DEGRADED, mask, order.index(outvoted[0]) + 1, present_mask
    return SAFE_STOP, mask, 0, present_mask


def unanimous(top1, logit=1.0):
    return {c: Input(True, top1, {top1: logit}) for c in CHANNELS}
