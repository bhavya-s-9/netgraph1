"""NetGraph process orchestrator.

Launches every backend FastAPI process via uvicorn subprocess in deterministic
order with readiness gates, port-collision safety, and graceful SIGINT
shutdown. Per `docs_netgraph/09-operations_runtime.md`.

Usage:
    python start.py            # full stack
    python start.py --no-ui    # backends only
    python start.py --check    # preflight only, no spawn

Cross-platform: Windows + macOS + Linux.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import platform
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.common.config import settings  # noqa: E402
from src.common.logging import configure_logging, logger  # noqa: E402

ALLOWED_KILLERS: frozenset[str] = frozenset(
    {
        "python",
        "python.exe",
        "pythonw.exe",
        "uvicorn",
        "uvicorn.exe",
        "node",
        "node.exe",
        "npm",
        "npm.exe",
        "vite",
        "vite.exe",
    }
)


@dataclass(frozen=True, slots=True)
class ProcessSpec:
    """Definition of one managed backend process."""

    name: str
    port: int
    module: str
    ready_timeout_sec: int


PROCESS_ORDER: tuple[ProcessSpec, ...] = (
    # Sim ready_timeout 180s: bootstrap generates 2000+ devices, computes
    # 1800 customer service paths, persists to Postgres + Neo4j on first boot.
    ProcessSpec("sim", settings.port_sim, "src.sim.main:app", 180),
    ProcessSpec("twin", settings.port_twin, "src.twin.main:app", 60),
    ProcessSpec("ingest", settings.port_ingest, "src.ingest.main:app", 30),
    ProcessSpec("napi", settings.port_napi, "src.napi.main:app", 30),
    ProcessSpec("agents", settings.port_agents, "src.agents.main:app", 30),
    ProcessSpec(
        "verdict_oracle", settings.port_verdict, "src.verdict_oracle.main:app", 15
    ),
)


def is_port_open(host: str, port: int, timeout: float = 0.4) -> bool:
    """Return True if a TCP listener accepts on host:port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        try:
            s.connect((host, port))
        except OSError:
            return False
        return True


def kill_port(port: int) -> None:
    """Terminate any process listening on `port`, but only safe ones.

    Refuses to kill processes whose executable name isn't in ALLOWED_KILLERS —
    avoids accidentally killing unrelated services that happen to use the port.
    """
    if not is_port_open("127.0.0.1", port):
        return

    holders: list[psutil.Process] = []
    for conn in psutil.net_connections(kind="inet"):
        if conn.laddr.port != port:
            continue
        # pid 0 / None is the Windows kernel idle / stale TIME_WAIT entry.
        if conn.pid is None or conn.pid == 0:
            continue
        try:
            holders.append(psutil.Process(conn.pid))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    for proc in holders:
        try:
            name = proc.name().lower()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if name not in ALLOWED_KILLERS:
            raise RuntimeError(
                f"port {port} held by {name!r} (pid {proc.pid}); refusing to kill"
            )
        logger.bind(process="start").warning(
            "killing previous holder", port=port, pid=proc.pid, name=name
        )
        with contextlib.suppress(psutil.NoSuchProcess, psutil.AccessDenied):
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except psutil.TimeoutExpired:
                proc.kill()


def spawn_backend(spec: ProcessSpec) -> subprocess.Popen[bytes]:
    """Launch one FastAPI process via the policy-aware uvicorn launcher.

    `scripts/run_uvicorn.py` installs `WindowsSelectorEventLoopPolicy`
    on Windows BEFORE importing uvicorn — without it, `python -m
    uvicorn` creates a ProactorEventLoop too early and psycopg's async
    pool times out on Twin / NAPI startup.
    """
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "run_uvicorn.py"),
        spec.module,
        "--host",
        "127.0.0.1",
        "--port",
        str(spec.port),
        "--no-server-header",
    ]
    env = os.environ.copy()
    # Ensure subprocess sees the same Python path.
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    creationflags = 0
    if platform.system() == "Windows":
        creationflags = subprocess.CREATE_NEW_CONSOLE  # noqa: F841  # used below
    return subprocess.Popen(  # noqa: S603
        cmd,
        cwd=str(ROOT),
        env=env,
        stdout=None,
        stderr=None,
        creationflags=creationflags if platform.system() == "Windows" else 0,
    )


def wait_ready(spec: ProcessSpec, *, poll_sec: float = 1.0) -> bool:
    """Poll `/ready` until 200 OK or timeout."""
    deadline = time.monotonic() + spec.ready_timeout_sec
    url = f"http://127.0.0.1:{spec.port}/ready"
    while time.monotonic() < deadline:
        with contextlib.suppress(httpx.HTTPError):
            r = httpx.get(url, timeout=2.0)
            if r.status_code == 200:
                return True
        time.sleep(poll_sec)
    return False


def tail_log(process_name: str, lines: int = 100) -> str:
    """Return the last `lines` of a process's log file (if present)."""
    log = ROOT / "logs" / f"{process_name}.log"
    if not log.exists():
        return "(no log file yet)"
    try:
        text = log.read_text(errors="replace").splitlines()
        return "\n".join(text[-lines:])
    except OSError:
        return "(log unreadable)"


def preflight_postgres() -> bool:
    """Lightweight TCP check that Postgres is listening."""
    dsn = settings.postgres_dsn
    # Extract host+port from dsn ``postgresql://user:pass@host:port/db``.
    try:
        host_section = dsn.split("@", 1)[1].split("/", 1)[0]
        host, port_s = host_section.split(":") if ":" in host_section else (host_section, "5432")
        port = int(port_s)
    except (IndexError, ValueError):
        logger.bind(process="start").error("malformed POSTGRES_DSN", dsn=dsn)
        return False
    ok = is_port_open(host, port, timeout=1.0)
    if not ok:
        logger.bind(process="start").error("postgres unreachable", host=host, port=port)
    return ok


def preflight_neo4j() -> bool:
    """Lightweight TCP check that Neo4j Bolt is listening."""
    uri = settings.neo4j_uri  # e.g. bolt://localhost:7687
    try:
        host_section = uri.split("://", 1)[1]
        host, port_s = host_section.split(":") if ":" in host_section else (host_section, "7687")
        port = int(port_s)
    except (IndexError, ValueError):
        logger.bind(process="start").error("malformed NEO4J_URI", uri=uri)
        return False
    ok = is_port_open(host, port, timeout=1.0)
    if not ok:
        logger.bind(process="start").error("neo4j unreachable", host=host, port=port)
    return ok


def spawn_ui() -> subprocess.Popen[bytes] | None:
    """Launch the Vite dev server if `ui/` exists with a package.json."""
    ui_dir = ROOT / "ui"
    if not (ui_dir / "package.json").exists():
        logger.bind(process="start").info("ui/ not initialised yet; skipping")
        return None
    npm_cmd = "npm.cmd" if platform.system() == "Windows" else "npm"
    cmd = [npm_cmd, "run", "dev"]
    creationflags = subprocess.CREATE_NEW_CONSOLE if platform.system() == "Windows" else 0
    return subprocess.Popen(cmd, cwd=str(ui_dir), creationflags=creationflags)  # noqa: S603


def main() -> int:
    configure_logging("start")
    parser = argparse.ArgumentParser(description="NetGraph orchestrator")
    parser.add_argument("--no-ui", action="store_true", help="skip the UI dev server")
    parser.add_argument(
        "--check", action="store_true", help="preflight Postgres + Neo4j only; do not spawn"
    )
    args = parser.parse_args()

    log = logger.bind(process="start")

    log.info("preflight postgres + neo4j")
    pg_ok = preflight_postgres()
    neo_ok = preflight_neo4j()
    if not pg_ok or not neo_ok:
        log.error("preflight failed", postgres=pg_ok, neo4j=neo_ok)
        return 1

    if args.check:
        log.info("preflight OK; --check requested, exiting")
        return 0

    spawned: list[tuple[ProcessSpec, subprocess.Popen[bytes]]] = []
    ui_proc: subprocess.Popen[bytes] | None = None

    def shutdown(*_: object) -> None:
        log.info("SIGINT received; broadcasting shutdown")
        for spec, p in reversed(spawned):
            with contextlib.suppress(ProcessLookupError):
                p.terminate()
                log.info("terminate sent", name=spec.name, pid=p.pid)
        if ui_proc is not None:
            with contextlib.suppress(ProcessLookupError):
                ui_proc.terminate()
        deadline = time.monotonic() + 60
        for spec, p in spawned:
            remaining = max(1.0, deadline - time.monotonic())
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(timeout=remaining)
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, shutdown)

    for spec in PROCESS_ORDER:
        if spec.name == "verdict_oracle" and not settings.judge_enabled:
            log.info("verdict_oracle disabled by config; skipping")
            continue
        log.info("starting", name=spec.name, port=spec.port)
        try:
            kill_port(spec.port)
        except RuntimeError as e:
            log.error(str(e))
            return 1

        proc = spawn_backend(spec)
        spawned.append((spec, proc))
        if not wait_ready(spec):
            log.error("not ready in time", name=spec.name, timeout=spec.ready_timeout_sec)
            sys.stderr.write(f"\n--- last {spec.name}.log ---\n")
            sys.stderr.write(tail_log(spec.name))
            sys.stderr.write("\n")
            shutdown()
            return 1
        log.info("ready", name=spec.name, port=spec.port)

    if not args.no_ui:
        ui_proc = spawn_ui()

    log.info(
        "all processes ready",
        sim=f"http://127.0.0.1:{settings.port_sim}",
        twin=f"http://127.0.0.1:{settings.port_twin}",
        ingest=f"http://127.0.0.1:{settings.port_ingest}",
        napi=f"http://127.0.0.1:{settings.port_napi}",
        agents=f"http://127.0.0.1:{settings.port_agents}",
        verdict=f"http://127.0.0.1:{settings.port_verdict}",
        ui=f"http://127.0.0.1:{settings.port_ui}" if ui_proc else "(skipped)",
    )

    # Keep parent alive until SIGINT.
    try:
        while True:
            for spec, p in spawned:
                if p.poll() is not None:
                    log.error("process exited", name=spec.name, code=p.returncode)
                    shutdown()
                    return 1
            time.sleep(2.0)
    except KeyboardInterrupt:
        shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
