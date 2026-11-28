"""Harbor v0.25.x environment detector and nop/oracle validation runner."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Awaitable

from app.core.config import AppConfig
from app.core.logging import get_logger
from app.models.harbor import (
    HarborAgentMode,
    HarborAgentModeResult,
    HarborAgentRunRequest,
    HarborEnvironmentStatus,
    HarborTaskPackage,
    HarborValidationReport,
    HarborValidationStatus,
)
from app.services.storage import LocalRepositoryStorage

logger = get_logger("harbor_runner")

_HARBOR_025_RE = re.compile(r"\b0\.25\.\d+\b")

SubprocessRunner = Callable[[list[str], int], Awaitable[tuple[int, str, str]]]


async def _default_subprocess_runner(command: list[str], timeout_seconds: int) -> tuple[int, str, str]:
    """Execute a CLI binary safely via create_subprocess_exec (no shell)."""
    proc = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=float(timeout_seconds))
    except asyncio.TimeoutError:
        proc.kill()
        await proc.communicate()
        return 124, "", f"Command timed out after {timeout_seconds}s"
    return (
        proc.returncode or 0,
        out_b.decode("utf-8", errors="replace").strip(),
        err_b.decode("utf-8", errors="replace").strip(),
    )


class HarborRunnerService:
    """Detects Harbor v0.25.x runtime readiness and executes `harbor run` (nop/oracle) honestly."""

    def __init__(
        self,
        config: AppConfig,
        *,
        subprocess_runner: SubprocessRunner | None = None,
    ) -> None:
        self.config = config
        self.storage = LocalRepositoryStorage(config)
        self._runner = subprocess_runner or _default_subprocess_runner

    async def inspect_environment(self) -> HarborEnvironmentStatus:
        """Inspect host Python, Git, Docker, and Harbor CLI availability without side effects."""
        py_major, py_minor, py_micro = sys.version_info[:3]
        py_ver = f"{py_major}.{py_minor}.{py_micro}"
        py_ok = (py_major, py_minor) >= (3, 12)

        blocking_reasons: list[str] = []
        if not py_ok:
            blocking_reasons.append(
                f"Host Python is {py_ver}; Harbor v0.25.x requires Python >=3.12."
            )

        git_bin = shutil.which(self.config.git_cli_bin)
        git_available = False
        git_version: str | None = None
        if git_bin:
            rc, out, _ = await self._runner([git_bin, "--version"], 5)
            if rc == 0 and out:
                git_available = True
                git_version = out.splitlines()[0].strip()
        if not git_available:
            blocking_reasons.append("Git CLI executable is unavailable on the host.")

        docker_bin = shutil.which(self.config.sandbox_policy.runtime)
        docker_available = False
        docker_version: str | None = None
        if docker_bin:
            rc, out, _ = await self._runner([docker_bin, "info", "--format", "{{.ServerVersion}}"], 6)
            if rc == 0 and out:
                docker_available = True
                docker_version = out.splitlines()[0].strip()
        if not docker_available:
            blocking_reasons.append(
                "Docker runtime/daemon is unavailable on this host. Container validation cannot execute."
            )

        harbor_bin = shutil.which(self.config.harbor_cli_bin)
        harbor_available = False
        harbor_version: str | None = None
        harbor_version_compatible = False
        if harbor_bin:
            rc, out, err = await self._runner([harbor_bin, "--version"], 5)
            combined = (out or err).strip()
            if rc == 0 and combined:
                harbor_available = True
                harbor_version = combined.splitlines()[0].strip()
                harbor_version_compatible = bool(_HARBOR_025_RE.search(harbor_version))
        if not harbor_available:
            blocking_reasons.append(
                "Harbor CLI ('harbor') is not installed on this host (expected harbor==0.25.*)."
            )
        elif not harbor_version_compatible:
            blocking_reasons.append(
                f"Detected Harbor CLI version {harbor_version!r} does not match expected 0.25.x."
            )

        can_run = (
            git_available
            and docker_available
            and harbor_available
            and harbor_version_compatible
            and py_ok
        )

        return HarborEnvironmentStatus(
            git_available=git_available,
            git_version=git_version,
            docker_available=docker_available,
            docker_version=docker_version,
            harbor_available=harbor_available,
            harbor_version=harbor_version,
            harbor_version_compatible=harbor_version_compatible,
            python_version=py_ver,
            harbor_python_compatible=py_ok,
            can_run_harbor=can_run,
            blocking_reasons=blocking_reasons,
        )

    async def validate_package(
        self,
        package: HarborTaskPackage,
        request: HarborAgentRunRequest,
    ) -> HarborValidationReport:
        """Run `harbor run` for `nop` (expected 0.0) and `oracle` (expected 1.0) or report unavailable."""
        env_status = await self.inspect_environment()
        harbor_bin = shutil.which(self.config.harbor_cli_bin) or self.config.harbor_cli_bin
        package_dir = Path(package.package_dir)

        results: list[HarborAgentModeResult] = []
        if not env_status.can_run_harbor:
            reason = " ".join(env_status.blocking_reasons) or "Harbor runtime environment is unavailable."
            for mode in request.modes:
                expected = 0.0 if mode == HarborAgentMode.NOP else 1.0
                planned_cmd = [
                    harbor_bin,
                    "run",
                    "-p",
                    str(package_dir),
                    "-a",
                    mode.value,
                    "-k",
                    "1",
                    "-o",
                    f"<output_dir>/{mode.value}",
                    "--no-delete",
                    "-y",
                ]
                results.append(
                    HarborAgentModeResult(
                        mode=mode,
                        command=planned_cmd,
                        status=HarborValidationStatus.UNAVAILABLE,
                        expected_reward=expected,
                        observed_reward=None,
                        reward_matched=False,
                        error_reason=reason,
                    )
                )
            report = HarborValidationReport(
                package_id=package.id,
                task_id=package.task_id,
                repository_id=package.repository_id,
                environment=env_status,
                results=results,
                overall_status=HarborValidationStatus.UNAVAILABLE,
                summary=f"Harbor validation unavailable: {reason}",
            )
            self.storage.save_harbor_validation(report)
            return report

        all_passed = True
        any_error = False

        with tempfile.TemporaryDirectory(prefix="harbor_run_") as tmp_out:
            for mode in request.modes:
                expected = 0.0 if mode == HarborAgentMode.NOP else 1.0
                out_dir = Path(tmp_out) / mode.value
                out_dir.mkdir(parents=True, exist_ok=True)
                cmd = [
                    harbor_bin,
                    "run",
                    "-p",
                    str(package_dir),
                    "-a",
                    mode.value,
                    "-k",
                    "1",
                    "-o",
                    str(out_dir),
                    "--no-delete",
                    "-y",
                ]
                started = time.monotonic()
                rc, stdout, stderr = await self._runner(cmd, request.timeout_seconds)
                duration = round(time.monotonic() - started, 3)

                observed_reward = self._extract_observed_reward(out_dir, stdout)
                reward_matched = observed_reward is not None and abs(observed_reward - expected) < 1e-6

                if rc == 0 and reward_matched:
                    mode_status = HarborValidationStatus.PASSED
                elif observed_reward is None and rc != 0:
                    mode_status = HarborValidationStatus.ERRORED
                    any_error = True
                    all_passed = False
                else:
                    mode_status = HarborValidationStatus.FAILED
                    all_passed = False

                err_reason = None
                if not reward_matched:
                    err_reason = (
                        f"Expected reward {expected} for agent '{mode.value}', "
                        f"observed {observed_reward!r} (exit_code={rc})."
                    )

                results.append(
                    HarborAgentModeResult(
                        mode=mode,
                        command=cmd,
                        status=mode_status,
                        expected_reward=expected,
                        observed_reward=observed_reward,
                        reward_matched=reward_matched,
                        exit_code=rc,
                        stdout=stdout[:50_000],
                        stderr=stderr[:50_000],
                        output_dir=str(out_dir),
                        error_reason=err_reason,
                        duration_seconds=duration,
                    )
                )

        overall_status = (
            HarborValidationStatus.PASSED
            if all_passed
            else (HarborValidationStatus.ERRORED if any_error else HarborValidationStatus.FAILED)
        )
        summary = (
            f"Harbor validation {overall_status.value}: "
            + ", ".join(
                f"{r.mode.value}={r.observed_reward if r.observed_reward is not None else r.status.value}"
                for r in results
            )
        )
        report = HarborValidationReport(
            package_id=package.id,
            task_id=package.task_id,
            repository_id=package.repository_id,
            environment=env_status,
            results=results,
            overall_status=overall_status,
            summary=summary,
        )
        self.storage.save_harbor_validation(report)
        return report

    @staticmethod
    def _extract_observed_reward(out_dir: Path, stdout: str) -> float | None:
        """Read reward.txt or Harbor result.json from output directory (never fabricate rewards)."""
        for reward_file in sorted(out_dir.rglob("reward.txt")):
            try:
                raw = reward_file.read_text(encoding="utf-8").strip()
                if raw:
                    return float(raw)
            except (OSError, ValueError):
                continue

        for result_file in sorted(out_dir.rglob("result.json")):
            try:
                data = json.loads(result_file.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    if "reward" in data and data["reward"] is not None:
                        return float(data["reward"])
                    verifier_res = data.get("verifier_result") or {}
                    rewards = verifier_res.get("rewards") or {}
                    if isinstance(rewards, dict) and "reward" in rewards:
                        return float(rewards["reward"])
            except (OSError, json.JSONDecodeError, ValueError, TypeError):
                continue

        match = re.search(r'"reward"\s*:\s*([01](?:\.\d+)?)', stdout)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                return None
        return None
