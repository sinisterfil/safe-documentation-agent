"""Optional Docker-only test execution. Never run target code on the host."""
from __future__ import annotations
import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from .core import Guard, SafetyError

def command(root, image, name, runner="unittest", timeout=60):
    guard = Guard(root)
    if not 1 <= timeout <= 300:
        raise SafetyError("Timeout must be 1–300 seconds.")
    if not image or image.startswith("-") or any(c.isspace() for c in image):
        raise SafetyError("Invalid Docker image.")
    # Docker --mount uses comma-delimited options; disallow ambiguous paths.
    if "," in str(guard.root):
        raise SafetyError("Repository path contains an unsupported comma.")
    test = (["python", "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
            if runner == "pytest" else ["python", "-B", "-m", "unittest", "discover", "-s", "tests"])
    return ["docker", "run", "--rm", "--name", name, "--pull", "never",
            "--network", "none", "--read-only", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--user", "65534:65534",
            "--cpus", "1", "--memory", "256m", "--memory-swap", "256m",
            "--pids-limit", "64", "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=32m",
            "--mount", f"type=bind,source={guard.root},target=/repo,readonly",
            "--workdir", "/repo", "--env", "PYTHONDONTWRITEBYTECODE=1",
            "--env", "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1", "--env", "HOME=/tmp",
            image, *test]

def run_tests(root, image="python:3.12-slim", runner="unittest", timeout=60):
    if not shutil.which("docker"):
        raise SafetyError("Docker is not installed. Tests were NOT executed on the host.")
    name = "safe-doc-" + uuid.uuid4().hex[:16]
    args = command(root, image, name, runner, timeout)
    # Bound retained output and terminate a noisy container before filling host disk.
    log = bytearray()
    import threading
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as p:
        def collect():
            while True:
                chunk = p.stdout.read(4096)
                if not chunk:
                    break
                if len(log) < 100_000:
                    log.extend(chunk[:100_000 - len(log)])
        thread = threading.Thread(target=collect, daemon=True)
        thread.start()
        try:
            rc = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15, check=False)
            p.kill()
            p.wait()
            rc = 124
        finally:
            thread.join(timeout=3)
    output = log.decode("utf-8", errors="replace")
    output = "".join(c if c in "\n\t" or c.isprintable() else f"\\u{ord(c):04x}" for c in output)
    return rc, output
