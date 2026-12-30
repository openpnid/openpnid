"""Run toolchain commands for the web dashboard — same commands as the CLI, via subprocess,
so the GUI holds no logic of its own. Output (stdout + stderr) is returned as text."""

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..diagrams import NOTHING_DRAWN
from ..i18n import _

TOOLCHAIN_DIR = Path(__file__).resolve().parents[2]      # folder that contains the openpnid package


def run(db, cmd: list[str], model_paths: dict) -> tuple[int, str, float]:
    """cmd: ['load', '{pfd}', '--prune'], ['check'], ... Returns (exit code, output, seconds).
    0.13.10: when a background job of the same project is still running (see start), this waits for it first: a Load must not
    run while a drawing is being generated from the same database."""
    wait_idle(db.root)
    args = [a.format(**model_paths) for a in cmd]
    env = dict(os.environ)
    env["PYTHONPATH"] = str(TOOLCHAIN_DIR) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONIOENCODING"] = "utf-8"
    argv = [sys.executable, "-m", "openpnid", *args]
    t0 = time.time()
    try:
        r = subprocess.run(argv, cwd=db.root, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        out = (r.stdout or "") + (("\n" + r.stderr) if r.stderr else "")
        return r.returncode, out.strip(), time.time() - t0
    except subprocess.TimeoutExpired:
        return 1, _("Timeout (600 s)"), time.time() - t0


# ---------------------------------------------------------------------------------------------- background jobs (0.13.10)
JOB_TIMEOUT = 600            # seconds, like the synchronous run

_jobs: dict[str, "Job"] = {}          # project root -> its last job (running, or finished and not dismissed)
_jobs_lock = threading.Lock()


class Job:
    """A toolchain command running in the background: the dashboard shows it in a bar on every page (label, seconds, the last
    lines of its output) instead of leaving the browser waiting on a page that does not answer. One job per project at a time."""

    def __init__(self, label: str):
        self.label = label
        self.t0 = time.time()
        self.t1: float | None = None
        self.code: int | None = None
        self.lines: list[str] = []
        self.dismissed = False
        self.timed_out = False
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self.t1 is None

    @property
    def secs(self) -> float:
        return (self.t1 or time.time()) - self.t0

    def add(self, line: str) -> None:
        with self._lock:
            self.lines.append(line)

    def tail(self, n: int = 6) -> list[str]:
        with self._lock:
            return [ln for ln in self.lines if ln.strip()][-n:]

    def output(self) -> str:
        with self._lock:
            return "\n".join(self.lines).strip()


def current(root) -> "Job | None":
    """The job of this project that is running, or finished and still shown (not dismissed); None when there is none."""
    with _jobs_lock:
        job = _jobs.get(str(root))
    if job is not None and not job.running and job.dismissed:
        return None
    return job


def running(root) -> "Job | None":
    job = current(root)
    return job if job is not None and job.running else None


def dismiss(root) -> None:
    with _jobs_lock:
        job = _jobs.get(str(root))
    if job is not None and not job.running:
        job.dismissed = True


def wait_idle(root, limit: float = JOB_TIMEOUT + 30) -> None:
    """Waits for the running job of the project (a synchronous command must not overlap it)."""
    end = time.time() + limit
    while running(root) is not None and time.time() < end:
        time.sleep(0.2)


def start(root, label: str, cmd: list[str], model_paths: dict, on_done=None, argv: list[str] | None = None,
          timeout: float = JOB_TIMEOUT, before: list[tuple[str, list[str]]] | None = None, keep_going: bool = False) -> "Job | None":
    """Starts the command in the background and returns its Job at once; None when the project already has a job running.
    on_done(job) is called from the worker thread when it ends. 'argv' replaces the command line (tests only).
    before (0.13.13): [(label, cmd)] run first, in order — the Loads of the models that changed. One that fails (exit 1) stops
    everything; one that skips records (exit 2) lets the command run and the job ends with code 2.
    keep_going (0.16.44, Update all): a step that is not a Load and fails does not stop the others; the job ends with code 1 and a
    summary of the steps."""
    root = Path(root)
    with _jobs_lock:
        old = _jobs.get(str(root))
        if old is not None and old.running:
            return None
        job = Job(label)
        _jobs[str(root)] = job
    if argv is None:
        args = [a.format(**model_paths) for a in cmd]
        argv = [sys.executable, "-m", "openpnid", *args]
    steps = [(lb, [sys.executable, "-m", "openpnid", *[a.format(**model_paths) for a in c]]) for lb, c in (before or [])] + [(None, argv)]
    env = dict(os.environ)
    env["PYTHONPATH"] = str(TOOLCHAIN_DIR) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"                        # the lines reach the bar while the command works

    def one(av) -> int:
        """Runs one command line, its output into the job line by line. Exit code (1 on timeout)."""
        proc = subprocess.Popen(av, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", bufsize=1)

        def stop():
            job.timed_out = True
            proc.kill()
        timer = threading.Timer(max(1.0, timeout - job.secs), stop)
        timer.daemon = True
        timer.start()
        try:
            for line in proc.stdout:
                job.add(line.rstrip("\r\n"))
            proc.wait()
        finally:
            timer.cancel()
            proc.stdout.close()
        if job.timed_out:
            job.add(_("Timeout ({seconds} s)").format(seconds=int(timeout)))
            return 1
        return proc.returncode

    def work():
        partial = False
        try:
            rc, failed, done = 0, False, []
            for lb, av in steps:
                if lb:
                    job.add(f"== {lb}")
                rc = one(av)
                done.append((lb or label, av[3:], rc))
                if lb and rc == 2:
                    partial = True                        # records skipped: said at the end, the command still runs
                elif lb and rc not in (0, NOTHING_DRAWN):
                    if keep_going and av[3:4] != ["load"]:       # 0.16.44: a drawing or a list that fails, the others go on
                        failed = True
                        job.add(_("{step} failed").format(step=lb))
                    else:
                        job.add(_("{step} failed: {label} was not run").format(step=lb, label=label))
                        break
                if lb:
                    job.add("")
            if keep_going:
                from .. import update_all as ua
                for line in ua.summary(done):
                    job.add(line)
            job.code = 1 if failed and rc in (0, 2) else (2 if (rc == 0 and partial) else rc)
            if partial:
                job.add(_("NOTE: a Load skipped some records (see above): what was generated does not contain them. Correct the model and generate again."))
        except OSError as e:
            job.add(str(e))
            job.code = 1
        finally:
            if on_done is not None:                      # while it still counts as running: whoever sees it ended sees its result too
                try:
                    on_done(job)
                except Exception:        # noqa: BLE001 — the bar must still say it ended
                    pass
            job.t1 = time.time()

    threading.Thread(target=work, daemon=True, name=f"job:{label}").start()
    return job
