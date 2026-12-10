"""Count diagnostics without retaining raw Apple or device responses."""
import collections
import time

_counts = collections.Counter()
_stages = collections.deque(maxlen=500)
_started = time.monotonic()
_categories = frozenset(("apple", "app", "device", "install", "pair", "portal", "sign", "web"))


def line(text):
    prefix = text.partition(":")[0]
    _counts[prefix if prefix in _categories else "other"] += 1


def summary():
    counts = [f"{name}: {count}" for name, count in sorted(_counts.copy().items())]
    return "\n".join(counts + list(_stages.copy()))


def stage(message):
    """Record only fixed diagnostic labels supplied by the installer."""
    _stages.append(f"+{time.monotonic() - _started:.1f}s {message}")
