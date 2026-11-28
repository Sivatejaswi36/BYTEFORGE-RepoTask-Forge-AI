"""Unit tests for DockerContainerExecutor, RuntimeRegistry, IsolatedWorkspaceManager, and diff applier."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import pytest

from app.core.errors import (
    SandboxExecutionError,
    SandboxUnavailableError,
    SecurityPolicyError,
    UnsupportedRuntimeError,
    ValidationFailedError,
)
from app.core.security import ContainerSandboxPolicy, validate_workspace_mount
from app.models.common import ExecutionStatus, TestFramework
from app.models.solution import FilePatch, PatchOperation
from app.services.container_sandbox import DockerContainerExecutor, SandboxCommandSpec
from app.services.execution_helpers import (
    IsolatedWorkspaceManager,
    apply_unified_diff,
    parse_container_test_output,
)
from app.services.runtime_registry import RuntimeRegistry


class _FakeSubprocess:
    def __init__(self, *, returncode: int = 0, stdout: bytes = b"", stderr: bytes = b"", hang: bool = False) -> None:
        self.returncode: int | None = None if hang else returncode
        self._final_rc = returncode
        self._stdout = stdout
        self._stderr = stderr
        self._hang = hang
        self.killed = False

    async def communicate(self) -> tuple[bytes, bytes]:
        if self._hang:
            await asyncio.sleep(5)
        self.returncode = self._final_rc
        return self._stdout, self._stderr

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    async def wait(self) -> int:
        return self.returncode or 0


def test_docker_executor_fails_safely_when_docker_missing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    executor = DockerContainerExecutor(ContainerSandboxPolicy())
    spec = SandboxCommandSpec(workspace_path=str(tmp_path), command=("python", "-m", "pytest"))
    with pytest.raises(SandboxUnavailableError, match="Refusing to fall back to host execution"):
        asyncio.run(executor.execute(spec))


def test_docker_command_enforces_hardening_and_rejects_sensitive_mounts_and_secrets(tmp_path: Path) -> None:
    policy = ContainerSandboxPolicy(cpu_limit=0.5, memory_limit="512m", pids_limit=64, timeout_seconds=30)
    executor = DockerContainerExecutor(policy)
    cmd = executor.build_docker_command(
        container_name="repotask-sbx-test",
        spec=SandboxCommandSpec(
            workspace_path=str(tmp_path),
            command=("python", "-m", "pytest"),
            env_vars={"CUSTOM_FLAG": "1"},
        ),
        runtime_executable="docker",
    )
    assert "--network=none" in cmd
    assert "--cap-drop=ALL" in cmd
    assert "--read-only" in cmd
    assert "--user=65534:65534" in cmd
    assert "--cpus=0.5" in cmd
    assert "--memory=512m" in cmd
    assert "--pids-limit=64" in cmd
    assert "CUSTOM_FLAG=1" in cmd

    with pytest.raises(SecurityPolicyError, match="Sensitive environment variable"):
        executor.build_docker_command(
            container_name="c1",
            spec=SandboxCommandSpec(
                workspace_path=str(tmp_path),
                command=("python",),
                env_vars={"LLM_API_KEY": "secret"},
            ),
            runtime_executable="docker",
        )

    with pytest.raises(SecurityPolicyError, match="forbidden"):
        validate_workspace_mount(str(Path.home()))

    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    with pytest.raises(SecurityPolicyError, match="sensitive host directory"):
        validate_workspace_mount(str(ssh_dir))


def test_docker_executor_handles_creation_failure_daemon_error_and_timeout_cleanup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: "docker")
    executor = DockerContainerExecutor(ContainerSandboxPolicy(timeout_seconds=5))
    recorded_cmds: list[tuple[str, ...]] = []

    # 1. Container creation failure (exit code 125)
    async def fake_exec_125(*args, **_kwargs):
        recorded_cmds.append(args)
        if args[1] == "run":
            return _FakeSubprocess(returncode=125, stderr=b"docker: invalid mount")
        return _FakeSubprocess(returncode=0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_125)
    with pytest.raises(SandboxExecutionError, match="exit code 125"):
        asyncio.run(executor.execute(SandboxCommandSpec(workspace_path=str(tmp_path), command=("python",))))

    # 2. Docker daemon unreachable
    async def fake_exec_daemon_down(*args, **_kwargs):
        if args[1] == "run":
            return _FakeSubprocess(returncode=1, stderr=b"Cannot connect to the Docker daemon at unix:///var/run/docker.sock")
        return _FakeSubprocess(returncode=0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_daemon_down)
    with pytest.raises(SandboxUnavailableError, match="Docker daemon is not running"):
        asyncio.run(executor.execute(SandboxCommandSpec(workspace_path=str(tmp_path), command=("python",))))

    # 3. Timeout kills process and runs `docker rm -f <name>` cleanup
    cleanup_calls: list[tuple[str, ...]] = []
    hanging_proc = _FakeSubprocess(hang=True)

    async def fake_exec_timeout(*args, **_kwargs):
        if args[1] == "run":
            return hanging_proc
        cleanup_calls.append(args)
        return _FakeSubprocess(returncode=0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_timeout)
    result = asyncio.run(
        executor.execute(
            SandboxCommandSpec(workspace_path=str(tmp_path), command=("python",), timeout_seconds=0.05)
        )
    )
    assert result.status == ExecutionStatus.TIMED_OUT
    assert result.exit_code == 124
    assert hanging_proc.killed is True
    assert any(call[1] == "rm" and call[2] == "-f" for call in cleanup_calls)


def test_runtime_registry_python_and_unsupported_languages() -> None:
    registry = RuntimeRegistry()
    assert registry.list_supported_languages() == ["python"]

    spec, fw = registry.resolve(primary_language="python", framework=TestFramework.PYTEST)
    assert fw == TestFramework.PYTEST
    assert spec.build_test_command(framework=fw, test_paths=["tests/test_a.py"])[:4] == (
        "python",
        "-m",
        "pytest",
        "-v",
    )

    with pytest.raises(UnsupportedRuntimeError, match="not supported"):
        registry.resolve(primary_language="rust")

    with pytest.raises(UnsupportedRuntimeError, match="not supported"):
        registry.resolve(primary_language="python", framework=TestFramework.JEST)


def test_isolated_workspace_manager_preserves_original_and_cleans_up_temp(tmp_path: Path) -> None:
    src = tmp_path / "original_ws"
    src.mkdir()
    (src / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (src / ".env").write_text("SECRET=do-not-copy\n", encoding="utf-8")

    patch = FilePatch(
        path="app.py",
        operation=PatchOperation.MODIFY,
        unified_diff="@@ -1,2 +1,2 @@\n def add(a, b):\n-    return a - b\n+    return a + b\n",
        lines_added=1,
        lines_removed=1,
    )
    manager = IsolatedWorkspaceManager()
    captured_temp: Path | None = None

    with manager.stage_execution_copy(
        source_workspace=src,
        patches=[patch],
        extra_files={"tests/test_add.py": "from app import add\ndef test_add(): assert add(1, 2) == 3\n"},
    ) as staged:
        captured_temp = staged
        assert staged != src
        assert "return a + b" in (staged / "app.py").read_text(encoding="utf-8")
        assert (staged / "tests" / "test_add.py").is_file()
        assert not (staged / ".env").exists()

    # Temp directory must be cleaned up and original workspace untouched
    assert captured_temp is not None and not captured_temp.exists()
    assert "return a - b" in (src / "app.py").read_text(encoding="utf-8")

    # Malformed diff fails cleanly
    with pytest.raises(ValidationFailedError, match="deletion mismatch"):
        apply_unified_diff("x = 1\n", "@@ -1,1 +1,1 @@\n-y = 2\n+y = 3\n", file_path="x.py")


def test_parse_container_test_output_extracts_individual_cases() -> None:
    from app.services.container_sandbox import ContainerExecutionResult

    res = ContainerExecutionResult(
        status=ExecutionStatus.FAILED,
        exit_code=1,
        stdout=(
            "tests/test_ops.py::test_add PASSED [ 50%]\n"
            "tests/test_ops.py::test_div FAILED [100%]\n"
            "FAILED tests/test_ops.py::test_div - ZeroDivisionError\n"
        ),
        stderr="",
        duration_seconds=0.42,
        image_used="repotask-sandbox:base",
    )
    metrics, cases = parse_container_test_output(res)
    assert metrics.total_tests == 2
    assert metrics.passed == 1
    assert metrics.failed == 1
    assert cases[1].failure_message == "ZeroDivisionError"
