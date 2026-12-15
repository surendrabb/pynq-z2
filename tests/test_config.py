#!/usr/bin/env python3
"""config.yaml load/validate tests, including the failure cases that matter."""

import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "common"))

import yaml
import config as C


def expect_error(mutate, needle):
    doc = copy.deepcopy(BASE)
    mutate(doc)
    try:
        C.Config(doc)
    except C.ConfigError as exc:
        assert needle in str(exc), "wanted %r in %r" % (needle, str(exc))
        return
    raise AssertionError("no error for %s" % needle)


BASE = C.load().raw
cfg = C.load()
assert cfg.addr("pynq2") == "192.168.1.103"
assert cfg.port("voter_udp") == 6000
assert cfg.tau("A-B") == cfg.voter["tau_a_b"]
assert cfg.tick_period() == 0.1

expect_error(lambda d: d["nodes"].pop("win"), "node 'win' missing")
expect_error(lambda d: d["nodes"]["pi"].pop("iface"), "'iface'")
expect_error(lambda d: d["nodes"]["pi"].__setitem__("bench", "pi"), "bench address")
expect_error(lambda d: d["ports"].__setitem__("voter_udp", "6000"), "not an int")
expect_error(lambda d: d["voter"].__setitem__("mode", "3oo5"), "voter mode")
expect_error(lambda d: d["tick"].__setitem__("rate_hz", 0), "out of range")
expect_error(lambda d: d["capture"].__setitem__("captures_per_tick", 0), "at least one")

# the budget check must actually bite: 3 captures cannot fit a 20 Hz tick
expect_error(lambda d: d["tick"].__setitem__("rate_hz", 20), "needs")

print("OK: config loads, accessors work, 8 failure cases rejected")
