"""What macOS says about the memory of one process and about swap (docs/AGENT5_RERANKER_RUNTIME.md, "Measuring the machine").

Used on both sides: the worker looks at itself, the project at the worker. Standard library only. Every figure is in bytes, or None where the
system does not give it: nothing is estimated."""

from __future__ import annotations

import ctypes
import os
import resource
import sys

_FLAVOR = 4                                                    # RUSAGE_INFO_V4 of <sys/resource.h>
_AFTER_UUID = 35                                               # its whole numbers of 64 bits, after 16 bytes of uuid
_FOOTPRINT, _HIGHEST = 7, 28                                   # ri_phys_footprint, ri_lifetime_max_phys_footprint


class _Usage(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16), ("values", ctypes.c_uint64 * _AFTER_UUID)]


class _Swap(ctypes.Structure):                                 # struct xsw_usage of <sys/sysctl.h>
    _fields_ = [("total", ctypes.c_uint64), ("free", ctypes.c_uint64), ("used", ctypes.c_uint64), ("page", ctypes.c_uint32), ("encrypted", ctypes.c_int32)]


def _system():
    return ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True) if sys.platform == "darwin" else None


def footprint(pid: int | None = None) -> tuple[int, int] | None:
    """(now, the highest since the process started): the physical footprint, which is what `/usr/bin/time -l` and Activity Monitor show. File pages that
    were only read do not count; memory of the graphics chip is expected to, which `backend.py` checks."""
    system, usage = _system(), _Usage()
    if system is None or system.proc_pid_rusage(os.getpid() if pid is None else pid, _FLAVOR, ctypes.byref(usage)) != 0:
        return None
    return usage.values[_FOOTPRINT], usage.values[_HIGHEST]


def resident_peak() -> int:
    """The highest resident size of this process. Another measure than the footprint, shown beside it and never added. macOS counts it in bytes, Linux
    in units of 1024."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def swap_used() -> int | None:
    """Of the whole machine, whoever uses it."""
    system, swap, size = _system(), _Swap(), ctypes.c_size_t(ctypes.sizeof(_Swap))
    if system is None or system.sysctlbyname(b"vm.swapusage", ctypes.byref(swap), ctypes.byref(size), None, ctypes.c_size_t(0)) != 0:
        return None
    return swap.used if size.value == ctypes.sizeof(_Swap) else None
