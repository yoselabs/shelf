from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

CGROUP_DIR = Path("/sys/fs/cgroup")


def host_cpus() -> int:
    affinity = getattr(os, "sched_getaffinity", None)
    try:
        if affinity is not None:
            return max(1, len(affinity(0)))
    except OSError:
        pass
    return os.cpu_count() or 1


def cgroup_quota(cgroup_dir: Path | None = None) -> int | None:
    root = CGROUP_DIR if cgroup_dir is None else cgroup_dir
    quota = period = ""
    try:
        quota, period = (root / "cpu.max").read_text(encoding="utf-8").split()[:2]
    except (OSError, ValueError):
        for folder in (root, root / "cpu", root / "cpu,cpuacct"):
            try:
                quota = (folder / "cpu.cfs_quota_us").read_text(encoding="utf-8").strip()
                period = (folder / "cpu.cfs_period_us").read_text(encoding="utf-8").strip()
                break
            except OSError:
                continue
        else:
            return None
    try:
        cpus = -(-int(quota) // int(period))
    except (ValueError, ZeroDivisionError):
        return None
    return cpus if cpus >= 1 else None


@dataclass(frozen=True)
class Cpus:
    host: int
    quota: int | None = None

    @classmethod
    def read(cls, cgroup_dir: Path | None = None) -> Cpus:
        return cls(host=host_cpus(), quota=cgroup_quota(cgroup_dir))

    @property
    def available(self) -> int:
        return self.host if self.quota is None else min(self.host, self.quota)


def available_cpus(cgroup_dir: Path | None = None) -> int:
    return Cpus.read(cgroup_dir).available
