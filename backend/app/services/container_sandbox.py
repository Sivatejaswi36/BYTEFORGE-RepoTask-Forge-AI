"""Isolated Docker/OCI container execution engine (untrusted code never runs on the host)."""

from __future__ import annotations

import asyncio
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable
from uuid import uuid4

from app.core.errors import (
    SandboxExecutionError,
    SandboxUnavailableError,
    SecurityPolicyError,
)
from app.core.logging import get_logger
from app.core.security import ContainerSandboxPolicy, validate_workspace_mount
from app.models.common import ExecutionStatus

logger = get_logger("container_sandbox")

_SAFE_ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_FORBIDDEN_ENV_SUBSTRINGS = ("API_KEY", "SECRET", "TOKEN", "PASSWORD", "CREDENTIAL", "AWS_")


@dataclass(frozen=True)
class SandboxCommandSpec:
    """Specification for running a command inside an ephemeral, network-isolated container."""

    workspace_path: str
    command: tuple[str, ...]
    env_vars: dict[str, str] = field(default_factory=dict)
    timeout_seconds: int = 120
    image_override: str | None = None


@dataclass(frozen=True)
class ContainerExecutionResult:
    """Observed output from a container-isolated execution."""

    status: ExecutionStatus
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float
    image_used: str


@runtime_checkable
class ContainerExecutorProtocol(Protocol):
    """Protocol implemented by container runtimes (e.g., Docker/Podman) in Phase 4."""

    policy: ContainerSandboxPolicy

    async def execute(self, spec: SandboxCommandSpec) -> ContainerExecutionResult: ...


class DockerContainerExecutor:
    """Executes untrusted repository tests strictly inside hardened Docker/OCI containers."""

    def __init__(self, policy: ContainerSandboxPolicy) -> None:
        if policy.allow_host_execution:
            raise SecurityPolicyError(
                "DockerContainerExecutor forbids host execution.",
                error_code="HOST_EXECUTION_FORBIDDEN",
            )
        self.policy = policy

    def build_docker_command(
        self,
        *,
        container_name: str,
        spec: SandboxCommandSpec,
        runtime_executable: str,
    ) -> list[str]:
        """Construct hardened `docker run` argument vector without shell execution."""
        if not spec.command:
            raise SandboxExecutionError(
                "SandboxCommandSpec.command cannot be empty.",
                error_code="EMPTY_SANDBOX_COMMAND",
            )

        ws_path = Path(spec.workspace_path).resolve()
        if not ws_path.is_dir():
            raise SandboxExecutionError(
                f"Sandbox workspace directory does not exist: {spec.workspace_path!r}",
                error_code="INVALID_SANDBOX_WORKSPACE",
            )
        safe_mount = validate_workspace_mount(str(ws_path))

        env_flags: list[str] = [
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "PYTHONUNBUFFERED=1",
            "-e",
            "HOME=/tmp",
        ]
        for key, value in sorted(spec.env_vars.items()):
            upper = key.upper()
            if not _SAFE_ENV_KEY_RE.match(upper):
                raise SecurityPolicyError(
                    f"Disallowed environment variable name {key!r} for container.",
                    error_code="INVALID_SANDBOX_ENV",
                )
            if any(tok in upper for tok in _FORBIDDEN_ENV_SUBSTRINGS):
                raise SecurityPolicyError(
                    f"Sensitive environment variable {key!r} cannot be passed into container.",
                    error_code="SECRET_ENV_FORBIDDEN",
                )
            env_flags.extend(["-e", f"{upper}={value}"])

        image = spec.image_override or self.policy.image
        flags = self.policy.to_docker_flags(safe_mount)
        return [
            runtime_executable,
            "run",
            "--name",
            container_name,
            *flags,
            *env_flags,
            image,
            *spec.command,
        ]

    async def execute(self, spec: SandboxCommandSpec) -> ContainerExecutionResult:
        """Run the specified command inside an ephemeral, network-isolated container."""
        runtime_executable = shutil.which(self.policy.runtime)
        if not runtime_executable:
            raise SandboxUnavailableError(
                (
                    f"Container runtime '{self.policy.runtime}' is not installed or not on PATH. "
                    "Refusing to fall back to host execution."
                ),
                details={"runtime": self.policy.runtime},
            )

        container_name = f"repotask-sbx-{uuid4().hex[:12]}"
        image_used = spec.image_override or self.policy.image
        cmd = self.build_docker_command(
            container_name=container_name,
            spec=spec,
            runtime_executable=runtime_executable,
        )
        effective_timeout = min(spec.timeout_seconds, self.policy.timeout_seconds)

        started = time.monotonic()
        proc: asyncio.subprocess.Process | None = None
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            raise SandboxUnavailableError(
                f"Failed to launch container runtime '{self.policy.runtime}': {exc}",
                details={"runtime": self.policy.runtime},
            ) from exc

        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(),
                timeout=effective_timeout,
            )
        except asyncio.TimeoutError:
            duration = round(time.monotonic() - started, 4)
            logger.warning(
                "Container %s timed out after %.2fs; forcing cleanup",
                container_name,
                duration,
            )
            await self._cleanup_process_and_container(proc, runtime_executable, container_name)
            return ContainerExecutionResult(
                status=ExecutionStatus.TIMED_OUT,
                exit_code=124,
                stdout="",
                stderr=f"Container execution timed out after {effective_timeout}s.",
                duration_seconds=duration,
                image_used=image_used,
            )

        duration = round(time.monotonic() - started, 4)
        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace")
        exit_code = proc.returncode if proc.returncode is not None else 1

        # Guarantee ephemeral container cleanup even on non-zero exits
        await self._force_remove_container(runtime_executable, container_name)

        lowered_err = stderr.lower()
        if "cannot connect to the docker daemon" in lowered_err or "is the docker daemon running" in lowered_err:
            raise SandboxUnavailableError(
                "Docker daemon is not running or unreachable. Refusing host execution fallback.",
                details={"runtime": self.policy.runtime, "stderr": stderr[:500]},
            )

        if exit_code == 125:
            raise SandboxExecutionError(
                f"Container creation or runtime startup failed (exit code 125): {stderr[:500]}",
                error_code="CONTAINER_CREATION_FAILED",
                details={"exit_code": exit_code, "image": image_used},
            )

        if exit_code == 0:
            status = ExecutionStatus.PASSED
        elif exit_code == 1:
            status = ExecutionStatus.FAILED
        else:
            status = ExecutionStatus.ERRORED

        logger.info(
            "Container %s finished status=%s exit_code=%d duration=%.3fs",
            container_name,
            status.value,
            exit_code,
            duration,
        )
        return ContainerExecutionResult(
            status=status,
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            duration_seconds=duration,
            image_used=image_used,
        )

    async def _cleanup_process_and_container(
        self,
        proc: asyncio.subprocess.Process,
        runtime_executable: str,
        container_name: str,
    ) -> None:
        try:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        except ProcessLookupError:
            pass
        await self._force_remove_container(runtime_executable, container_name)

    async def _force_remove_container(self, runtime_executable: str, container_name: str) -> None:
        try:
            rm_proc = await asyncio.create_subprocess_exec(
                runtime_executable,
                "rm",
                "-f",
                container_name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(rm_proc.wait(), timeout=5.0)
        except Exception:
            pass
