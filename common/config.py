"""Load and validate config.yaml.

Everything that needs an address, port, rate or tolerance goes through here so a
wrong bench setup fails at startup with a clear message instead of as a silent
timeout mid-run.
"""

import os

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT = os.path.join(HERE, "..", "config.yaml")

REQUIRED_NODES = ("pi", "bench2", "pynq1", "pynq2", "linux", "win")
REQUIRED_PORTS = ("voter_udp", "collector_udp", "relay_udp", "tick_udp",
                  "control_tcp", "quest_tcp")
MODES = ("1oo2-same-gpu", "1oo2-a-b", "2oo3-a-b-c", "2oo4")


class ConfigError(ValueError):
    pass


class Config:
    def __init__(self, doc):
        self.raw = doc
        self.tick = doc["tick"]
        self.nodes = doc["nodes"]
        self.ports = doc["ports"]
        self.voter = doc["voter"]
        self.capture = doc["capture"]
        self.model = doc["model"]
        self.alarm_budget = doc["alarm_budget"]
        self._check()

    def _check(self):
        for key in REQUIRED_NODES:
            if key not in self.nodes:
                raise ConfigError("node %r missing" % key)
            node = self.nodes[key]
            for field in ("bench", "role", "iface"):
                if field not in node:
                    raise ConfigError("node %r missing %r" % (key, field))
            if node["bench"].count(".") != 3:
                raise ConfigError("node %r has no bench address" % key)
        for key in REQUIRED_PORTS:
            if not isinstance(self.ports.get(key), int):
                raise ConfigError("port %r missing or not an int" % key)
        if self.voter["mode"] not in MODES:
            raise ConfigError("unknown voter mode %r" % self.voter["mode"])
        if not 1 <= self.tick["rate_hz"] <= 30:
            raise ConfigError("tick rate %r out of range" % self.tick["rate_hz"])
        if self.capture["captures_per_tick"] < 1:
            raise ConfigError("need at least one capture per tick")
        # the decode budget: captures must fit inside one tick, with headroom
        budget_ms = 1000.0 / self.tick["rate_hz"]
        # one capture period at 60 Hz per capture
        need = self.capture["captures_per_tick"] * (1000.0 / 60.0)
        if need >= budget_ms:
            raise ConfigError(
                "captures_per_tick %.0f needs %.0f ms but the tick is %.0f ms"
                % (self.capture["captures_per_tick"], need, budget_ms))

    # convenience
    def addr(self, node):
        return self.nodes[node]["bench"]

    def port(self, name):
        return self.ports[name]

    def tau(self, pair):
        return self.voter["tau_" + pair.lower().replace("-", "_")]

    def tick_period(self):
        return 1.0 / self.tick["rate_hz"]


def load(path=None):
    path = path or os.environ.get("BENCH_CONFIG") or DEFAULT
    with open(path, "r", encoding="utf-8") as fh:
        return Config(yaml.safe_load(fh))
