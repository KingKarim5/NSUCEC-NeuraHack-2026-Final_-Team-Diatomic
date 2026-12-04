"""Fault injection switches used for the resilience demo.

  temporal / hydraulic / reports / impact : that intelligence role raises -> fusion uses remaining roles
  fusion                                   : fusion policy unavailable -> transparent fallback ranker
  db                                       : database unavailable -> cached snapshot, read-only UI
"""
import threading

KNOWN = ("temporal", "hydraulic", "reports", "impact", "fusion", "db")
_state = {k: False for k in KNOWN}
_lock = threading.Lock()


class InjectedFault(RuntimeError):
    pass


def set_fault(name, on):
    if name not in KNOWN:
        raise KeyError(name)
    with _lock:
        _state[name] = bool(on)


def is_on(name):
    return _state.get(name, False)


def check(name):
    if _state.get(name):
        raise InjectedFault(f"{name} unavailable (injected fault)")


def snapshot():
    return dict(_state)


def clear():
    with _lock:
        for k in _state:
            _state[k] = False
