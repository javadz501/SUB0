import os
import time
import socket
import signal
import subprocess
import logging
import requests
import shutil
import resource
from functools import lru_cache
from url_security import PinnedHTTPSAdapter, UnsafeURLError, validate_public_https_url
from typing import List, Optional, Set
from contextlib import closing, contextmanager

logger = logging.getLogger(__name__)

def safe_config_protocol(value) -> str:
    """Extract only a protocol label; never return proxy credentials or endpoints."""
    if isinstance(value, str):
        protocol, separator, _ = value.partition("://")
        if not separator:
            return "UNKNOWN"
    elif isinstance(value, dict):
        protocol = value.get("type", "UNKNOWN")
    else:
        return "UNKNOWN"

    if (
        isinstance(protocol, str)
        and protocol
        and len(protocol) <= 32
        and protocol.isascii()
        and all(char.isalnum() or char in "_-" for char in protocol)
    ):
        return protocol.upper()
    return "UNKNOWN"



def find_free_port(exclude: Optional[Set[int]] = None) -> int:
    exclude = exclude or set()
    max_attempts = 20
    for attempt in range(max_attempts):
        with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
            try:
                s.bind(('127.0.0.1', 0))
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                port = s.getsockname()[1]

                if port in exclude:
                    continue
                
                with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as test_sock:
                    test_sock.settimeout(0.1)
                    try:
                        test_sock.connect(('127.0.0.1', port))
                        continue
                    except (socket.error, socket.timeout):
                        return port
            except OSError as e:
                if attempt == max_attempts - 1:
                    logger.error(f"Failed to find free port after {max_attempts} attempts: {e}")
                    raise
                time.sleep(0.1)
                continue
    raise RuntimeError("Could not find a free port")

def wait_for_port(process, port: int, max_wait: float = 3.0, poll_interval: float = 0.05) -> bool:
    elapsed = 0.0
    while elapsed < max_wait:
        if process.poll() is not None:
            return False
        with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
            s.settimeout(0.2)
            try:
                s.connect(('127.0.0.1', port))
                return True
            except (socket.error, socket.timeout):
                pass
        time.sleep(poll_interval)
        elapsed += poll_interval
    return process.poll() is None

def get_usable_test_urls(candidate_urls: List[str], timeout: int = 6) -> List[str]:
    usable = []
    safe_candidates = []
    session = requests.Session()
    session.trust_env = False
    session.mount("https://", PinnedHTTPSAdapter())
    try:
        for url in candidate_urls:
            try:
                safe_url = validate_public_https_url(url)
                safe_candidates.append(safe_url)
                response = session.get(safe_url, timeout=timeout, allow_redirects=False, stream=True)
                try:
                    if response.status_code in (200, 204):
                        usable.append(safe_url)
                finally:
                    response.close()
            except UnsafeURLError as exc:
                logger.warning("Rejected unsafe test endpoint %s: %s", url, exc)
            except Exception as exc:
                logger.warning("Test endpoint unreachable, skipping: %s (%s)", url, str(exc)[:80])
    finally:
        session.close()
    if not usable:
        logger.warning("No test endpoints passed preflight; retaining only validated HTTPS endpoints")
        return safe_candidates
    return usable


@lru_cache(maxsize=32)
def validate_test_url(url: str) -> str:
    return validate_public_https_url(url)


def prepare_sandbox_file(path: str) -> None:
    gid = os.environ.get("SUB0_SANDBOX_GID")
    if gid is None:
        return
    if not gid.isdigit():
        raise RuntimeError("Invalid SUB0_SANDBOX_GID")
    sudo = shutil.which("sudo")
    if not sudo:
        raise RuntimeError("sudo is required to set sandbox file ownership")
    subprocess.run([sudo, "-n", "chgrp", gid, path], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    os.chmod(path, 0o640)


def build_sandbox_invocation(command: List[str]):
    uid = os.environ.get("SUB0_SANDBOX_UID")
    gid = os.environ.get("SUB0_SANDBOX_GID")
    if uid is None and gid is None:
        return list(command), os.environ.copy(), False
    if not uid or not gid or not uid.isdigit() or not gid.isdigit():
        raise RuntimeError("Incomplete or invalid SUB0 sandbox identity")
    sudo = shutil.which("sudo")
    setpriv = shutil.which("setpriv")
    if not sudo or not setpriv:
        raise RuntimeError("The SUB0 process sandbox requires sudo and setpriv")
    sandbox_env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": os.environ.get("SUB0_SANDBOX_HOME", "/tmp/sub0-sandbox-home"),
        "TMPDIR": "/tmp",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }
    sandbox_command = [
        sudo, "-n", setpriv, f"--reuid={uid}", f"--regid={gid}",
        "--clear-groups", "--no-new-privs", "--bounding-set=-all",
        "--inh-caps=-all", "--", *command,
    ]
    return sandbox_command, sandbox_env, True


def _sandbox_preexec():
    os.setsid()
    limits = (
        (resource.RLIMIT_CPU, (900, 900)),
        (resource.RLIMIT_FSIZE, (64 * 1024 * 1024, 64 * 1024 * 1024)),
        (resource.RLIMIT_NOFILE, (512, 512)),
        (resource.RLIMIT_NPROC, (256, 256)),
        (resource.RLIMIT_CORE, (0, 0)),
    )
    for limit, value in limits:
        try:
            resource.setrlimit(limit, value)
        except (OSError, ValueError):
            raise RuntimeError(f"Unable to apply sandbox resource limit {limit}")

def rotate_urls(urls: List[str], offset: int) -> List[str]:
    if not urls:
        return urls
    offset = offset % len(urls)
    return urls[offset:] + urls[:offset]

def median_of(values: List[int]) -> int:
    if not values:
        return 999999
    ordered = sorted(values)
    return ordered[len(ordered) // 2]

@contextmanager
def managed_process(command: List[str]):
    process = None
    try:
        sandbox_command, sandbox_env, sandbox_enabled = build_sandbox_invocation(command)
        process = subprocess.Popen(
            sandbox_command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=sandbox_env,
            preexec_fn=_sandbox_preexec if sandbox_enabled else os.setsid
        )
        yield process
    finally:
        if process:
            try:
                if process.poll() is None:
                    os.killpg(os.getpgid(process.pid), signal.SIGTERM)
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                        process.wait(timeout=1)
            except (ProcessLookupError, OSError) as e:
                logger.debug(f"Process cleanup error (ignorable): {e}")
            except Exception as e:
                logger.warning(f"Unexpected error during process cleanup: {e}")