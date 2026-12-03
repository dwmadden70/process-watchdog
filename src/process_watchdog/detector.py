import getpass
import platform
import subprocess
from dataclasses import dataclass

import psutil  # type: ignore[reportMissingModuleSource]

CURRENT_OS = platform.system()


@dataclass
class ProcessInfo:
    pid: int
    name: str
    username: str
    status: str
    cpu_percent: float
    cmdline: list[str]
    is_hung: bool


def get_windows_unresponsive_pids() -> set[int]:
    """Fetches all Windows 'NOT RESPONDING' PIDs in a single fast call."""
    if CURRENT_OS != "Windows":
        return set()
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        output = subprocess.check_output(
            ["tasklist", "/FI", "STATUS eq NOT RESPONDING", "/FO", "CSV", "/NH"],
            text=True,
            creationflags=creationflags,
        )
        pids: set[int] = set()
        for line in output.strip().splitlines():
            parts = line.split('","')
            if len(parts) >= 2 and parts[1].isdigit():
                pids.add(int(parts[1]))
        return pids
    except (subprocess.SubprocessError, OSError):
        return set()


class ProcessScanner:
    """Maintains process handles across scans for non-blocking CPU measurement."""

    def __init__(self) -> None:
        self._proc_cache: dict[int, psutil.Process] = {}

    def scan(
        self,
        user_only: bool = False,
        cpu_threshold: float = 90.0,
    ) -> list[ProcessInfo]:
        current_user = getpass.getuser().lower() if user_only else ""
        unresponsive_pids = get_windows_unresponsive_pids()
        results: list[ProcessInfo] = []
        active_pids: set[int] = set()

        for proc in psutil.process_iter(["pid", "name", "username", "status", "cmdline"]):
            try:
                pid = proc.info["pid"]
                if pid == 0:
                    continue
                active_pids.add(pid)

                username = proc.info.get("username") or ""
                if user_only and current_user not in username.lower():
                    continue

                cached = self._proc_cache.get(pid)
                if cached is None:
                    self._proc_cache[pid] = proc
                    cpu = proc.cpu_percent(interval=None)
                else:
                    cpu = cached.cpu_percent(interval=None)

                status = proc.info.get("status") or "unknown"
                is_hung = (
                    status == psutil.STATUS_ZOMBIE
                    or cpu > cpu_threshold
                    or pid in unresponsive_pids
                )

                results.append(
                    ProcessInfo(
                        pid=pid,
                        name=proc.info.get("name") or "Unknown",
                        username=username,
                        status=status,
                        cpu_percent=round(cpu, 1),
                        cmdline=proc.info.get("cmdline") or [],
                        is_hung=is_hung,
                    )
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        for stale_pid in set(self._proc_cache) - active_pids:
            del self._proc_cache[stale_pid]

        results.sort(key=lambda p: (not p.is_hung, -p.cpu_percent, p.name.lower()))
        return results


def reset_process(proc_info: ProcessInfo) -> tuple[bool, str]:
    """Terminates a hung process and attempts to restart it across OSes."""
    try:
        proc = psutil.Process(proc_info.pid)
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except psutil.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)
    except psutil.NoSuchProcess:
        return False, f"Process {proc_info.pid} ({proc_info.name}) no longer exists."
    except psutil.AccessDenied:
        return (
            False,
            f"Permission denied stopping PID {proc_info.pid}. Run as Administrator/sudo.",
        )
    except (psutil.Error, OSError) as exc:
        return False, f"Failed to stop PID {proc_info.pid}: {exc}"

    if not proc_info.cmdline:
        return (
            True,
            f"Stopped PID {proc_info.pid} ({proc_info.name}), but launch command was unavailable to restart.",
        )

    try:
        if CURRENT_OS == "Darwin" and ".app/Contents/MacOS/" in proc_info.cmdline[0]:
            app_path = proc_info.cmdline[0].split(".app/")[0] + ".app"
            subprocess.Popen(["open", "-n", app_path])
        elif CURRENT_OS == "Windows":
            creationflags = getattr(subprocess, "DETACHED_PROCESS", 0)
            subprocess.Popen(proc_info.cmdline, creationflags=creationflags)
        else:
            subprocess.Popen(proc_info.cmdline, start_new_session=True)
        return True, f"Successfully restarted {proc_info.name} (was PID {proc_info.pid})."
    except (psutil.Error, OSError) as exc:
        return (
            True,
            f"Stopped PID {proc_info.pid}, but failed to restart: {exc}",
        )
