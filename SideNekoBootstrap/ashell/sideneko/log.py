"""Count diagnostics without retaining raw Apple or device responses."""
import collections

_counts = collections.Counter()
_categories = frozenset(("apple", "app", "device", "install", "pair", "portal", "sign", "web"))


def line(text):
    prefix = text.partition(":")[0]
    _counts[prefix if prefix in _categories else "other"] += 1


def summary():
    return "\n".join(f"{name}: {count}" for name, count in sorted(_counts.copy().items()))
