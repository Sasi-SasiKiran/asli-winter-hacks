"""Registrable domain boundaries from a bundled Public Suffix List snapshot."""
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def rules():
    path = Path(__file__).with_name("data") / "public_suffix_list.dat"
    sets = [set(), set()]
    mode = 0
    for raw in path.read_text(encoding="utf-8").splitlines():
        if raw.startswith("// ===BEGIN PRIVATE DOMAINS==="):
            mode = 1
        line = raw.strip()
        if line and not line.startswith("//"):
            sets[mode].add(line.encode("idna").decode("ascii").lower())
    return sets[0], sets[0] | sets[1]


def registrable(host, *, icann_only=False):
    suffix_rules = rules()[0 if icann_only else 1]
    labels = host.lower().split(".")
    width = 1
    for i in range(len(labels)):
        suffix = ".".join(labels[i:])
        size = len(labels) - i
        if "!" + suffix in suffix_rules:
            width = size - 1
            break
        if suffix in suffix_rules:
            width = max(width, size)
        if i > 0 and "*." + suffix in suffix_rules:
            width = max(width, size + 1)
    return ".".join(labels[-(width + 1):]) if len(labels) > width else None
