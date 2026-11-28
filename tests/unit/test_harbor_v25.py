"""Unit tests for Harbor v0.25.x packager, TOML/secrecy validation, ZIP export, and runner."""

from __future__ import annotations

import asyncio
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

from app.core.config import AppConfig
from app.core.errors import HarborValidationError
from app.models.common import ExecutionStatus, TaskCategory, TaskDifficulty, TestFramework
from app.models.harbor import (
    HarborAgentMode,
    HarborAgentRunRequest,
    HarborBatchPackageRequest,
    HarborPackageRequest,
    HarborValidationStatus,
)
from app.models.repository import Repository, RepositoryFile, RepositorySourceType
from app.models.solution import FilePatch, PatchOperation, ReferenceSolution
from app.models.task import CodingTask, TaskRequirement
from app.models.testing import TestCaseSpec, TestSuite
from app.services.harbor_packager import HarborPackagerService
from app.services.harbor_runner import HarborRunnerService
from app.services.storage import LocalRepositoryStorage


def _seed_harbor_artifacts(tmp_path: Path, *, commit_sha: str | None = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"):
    cfg = AppConfig(storage_root=str(tmp_path / "storage"))
    storage = LocalRepositoryStorage(cfg)
    repo = Repository(
        name="click",
        source_type=RepositorySourceType.GIT_HTTPS,
        source_reference="https://github.com/pallets/click",
        commit_sha=commit_sha,
        total_files=2,
        total_bytes=200,
        primary_language="python",
        baseline_tests=["tests/test_existing.py::test_existing_echo"],
        baseline_test_count=1,
        hackathon_approved=True,
        files=[
            RepositoryFile(path="src/click/core.py", language="python", size_bytes=100, sha256="a" * 64, line_count=5),
            RepositoryFile(
                path="tests/test_existing.py",
                language="python",
                size_bytes=100,
                sha256="b" * 64,
                line_count=4,
                is_test_file=True,
            ),
        ],
    )
    storage.initialize_workspace(repo.id)
    storage.save_repository(repo)

    task = CodingTask(
        repository_id=repo.id,
        title="Add explicit strict_env flag to Option",
        problem_statement="Allow click.Option to enforce strict environment variable parsing without fallback.",
        rationale="Helps CLIs reject malformed env config explicitly.",
        category=TaskCategory.FEATURE,
        difficulty=TaskDifficulty.MEDIUM,
        requirements=[
            TaskRequirement(
                id="REQ-1",
                title="Add strict_env flag",
                description="Support strict_env=True on Option.",
                acceptance_criteria=["Option accepts strict_env bool keyword argument"],
                target_files=["src/click/core.py"],
            )
        ],
        affected_paths=["src/click/core.py"],
        constraints=["Preserve existing defaults when strict_env is False."],
        base_commit_sha=commit_sha,
    )
    storage.save_task(task)

    solution = ReferenceSolution(
        task_id=task.id,
        repository_id=repo.id,
        summary="Implement strict_env handling inside Option.__init__.",
        explanation="Checks env value before returning.",
        patches=[
            FilePatch(
                path="src/click/core.py",
                operation=PatchOperation.MODIFY,
                unified_diff="@@ -1 +1,2 @@\n def opt():\n+    strict_env = True\n     return None\n",
                lines_added=1,
                lines_removed=0,
            )
        ],
        addressed_requirement_ids=["REQ-1"],
        patch_sha256="c" * 64,
        model_identifier="openai:gpt-4o",
    )
    storage.save_solution(solution)

    suite = TestSuite(
        task_id=task.id,
        repository_id=repo.id,
        solution_id=solution.id,
        framework=TestFramework.PYTEST,
        test_files={
            "tests/test_strict_env.py": "def test_strict_env_flag():\n    assert True\n"
        },
        test_cases=[
            TestCaseSpec(
                name="test_strict_env_flag",
                file_path="tests/test_strict_env.py",
                target_requirement_id="REQ-1",
                test_type="positive",
                description="Verify strict_env flag behavior.",
            )
        ],
        syntax_validated=True,
        execution_status=ExecutionStatus.PENDING,
        is_independently_verified=False,
    )
    storage.save_test_suite(suite)
    return cfg, repo, task, solution, suite


def test_harbor_packager_creates_valid_package_and_zip_exports(tmp_path: Path) -> None:
    cfg, repo, task, solution, suite = _seed_harbor_artifacts(tmp_path)
    packager = HarborPackagerService(cfg)

    pkg = packager.package_task(
        HarborPackageRequest(
            repository_id=repo.id,
            task_id=task.id,
            solution_id=solution.id,
            test_suite_id=suite.id,
        )
    )
    assert pkg.validation.is_valid is True
    assert pkg.validation.toml_parsed is True
    assert pkg.validation.schema_version == "1.4"
    assert pkg.base_commit == "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
    assert pkg.fail_to_pass == ["tests/test_strict_env.py::test_strict_env_flag"]
    assert pkg.pass_to_pass == ["tests/test_existing.py::test_existing_echo"]

    parsed_toml = tomllib.loads(pkg.files["task.toml"])
    assert parsed_toml["metadata"]["base_commit"] == repo.commit_sha
    assert parsed_toml["environment"]["allow_internet"] is False
    assert "test_strict_env_flag" not in pkg.files["instruction.md"]
    assert "strict_env = True" not in pkg.files["instruction.md"]

    pkg_dir = Path(pkg.package_dir)
    for rel in (
        "instruction.md",
        "task.toml",
        "environment/Dockerfile",
        "solution/solve.sh",
        "solution/solution.patch",
        "tests/test.sh",
        "tests/fail_to_pass.json",
        "tests/pass_to_pass.json",
        "tests/test_strict_env.py",
    ):
        assert (pkg_dir / rel).is_file()

    single_zip = packager.export_single_zip(pkg)
    with zipfile.ZipFile(io.BytesIO(single_zip), "r") as zf:
        names = set(zf.namelist())
        assert f"{pkg.task_slug}/task.toml" in names
        assert f"{pkg.task_slug}/tests/fail_to_pass.json" in names


def test_harbor_packager_rejects_missing_base_commit(tmp_path: Path) -> None:
    cfg, repo, task, solution, suite = _seed_harbor_artifacts(tmp_path, commit_sha=None)
    packager = HarborPackagerService(cfg)

    with pytest.raises(HarborValidationError) as exc_info:
        packager.package_task(
            HarborPackageRequest(
                repository_id=repo.id,
                task_id=task.id,
                solution_id=solution.id,
                test_suite_id=suite.id,
            )
        )
    assert exc_info.value.error_code == "MISSING_BASE_COMMIT"


def test_harbor_runner_reports_honest_unavailable_without_fake_rewards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg, repo, task, solution, suite = _seed_harbor_artifacts(tmp_path)
    pkg = HarborPackagerService(cfg).package_task(
        HarborPackageRequest(
            repository_id=repo.id,
            task_id=task.id,
            solution_id=solution.id,
            test_suite_id=suite.id,
        )
    )

    monkeypatch.setattr("shutil.which", lambda name: None)
    runner = HarborRunnerService(cfg)
    report = asyncio.run(
        runner.validate_package(
            pkg,
            HarborAgentRunRequest(package_id=pkg.id, modes=[HarborAgentMode.NOP, HarborAgentMode.ORACLE]),
        )
    )
    assert report.overall_status == HarborValidationStatus.UNAVAILABLE
    assert report.environment.can_run_harbor is False
    assert len(report.results) == 2
    assert all(r.status == HarborValidationStatus.UNAVAILABLE for r in report.results)
    assert all(r.observed_reward is None and r.reward_matched is False for r in report.results)


def test_harbor_runner_executes_nop_zero_and_oracle_one_when_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg, repo, task, solution, suite = _seed_harbor_artifacts(tmp_path)
    pkg = HarborPackagerService(cfg).package_task(
        HarborPackageRequest(
            repository_id=repo.id,
            task_id=task.id,
            solution_id=solution.id,
            test_suite_id=suite.id,
        )
    )

    monkeypatch.setattr(sys, "version_info", (3, 12, 3, "final", 0))
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")

    async def _fake_runner(cmd: list[str], timeout: int):
        exe = Path(cmd[0]).name
        if exe == "git":
            return 0, "git version 2.47.0", ""
        if exe == "docker":
            return 0, "27.3.1", ""
        if exe == "harbor" and cmd[1] == "--version":
            return 0, "harbor 0.25.0", ""
        if exe == "harbor" and cmd[1] == "run":
            agent_idx = cmd.index("-a") + 1
            mode = cmd[agent_idx]
            out_idx = cmd.index("-o") + 1
            out_dir = Path(cmd[out_idx]) / "trial-1" / "verifier"
            out_dir.mkdir(parents=True, exist_ok=True)
            reward = "0.0" if mode == "nop" else "1.0"
            (out_dir / "reward.txt").write_text(reward, encoding="utf-8")
            return 0, json.dumps({"reward": float(reward)}), ""
        return 1, "", "unexpected command"

    runner = HarborRunnerService(cfg, subprocess_runner=_fake_runner)
    report = asyncio.run(
        runner.validate_package(
            pkg,
            HarborAgentRunRequest(package_id=pkg.id, modes=[HarborAgentMode.NOP, HarborAgentMode.ORACLE]),
        )
    )
    assert report.overall_status == HarborValidationStatus.PASSED
    assert [r.observed_reward for r in report.results] == [0.0, 1.0]
    assert all(r.reward_matched for r in report.results)


def test_five_package_batch_patch_apply_and_combined_zip_extraction(tmp_path: Path) -> None:
    cfg = AppConfig(storage_root=str(tmp_path / "storage"))
    storage = LocalRepositoryStorage(cfg)
    commit = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
    repo = Repository(
        name="click-batch",
        source_type=RepositorySourceType.GIT_HTTPS,
        source_reference="https://github.com/pallets/click",
        commit_sha=commit,
        total_files=6,
        total_bytes=600,
        primary_language="python",
        baseline_tests=["tests/test_existing.py::test_existing_echo"],
        baseline_test_count=1,
        hackathon_approved=True,
        files=[
            RepositoryFile(path=f"src/click/mod_{i}.py", language="python", size_bytes=80, sha256="a" * 64, line_count=3)
            for i in range(1, 6)
        ]
        + [
            RepositoryFile(
                path="tests/test_existing.py",
                language="python",
                size_bytes=50,
                sha256="b" * 64,
                line_count=2,
                is_test_file=True,
            )
        ],
    )
    ws = storage.initialize_workspace(repo.id)
    (ws / "src" / "click").mkdir(parents=True, exist_ok=True)
    for i in range(1, 6):
        (ws / "src" / "click" / f"mod_{i}.py").write_text(
            f"def feat_{i}(val: str) -> str:\n    return val\n",
            encoding="utf-8",
        )
    storage.save_repository(repo)

    titles = [
        "Support structured JSON help output",
        "Add env prefix cascading option",
        "Expose completion cache TTL setting",
        "Allow deferred validation hooks",
        "Configure strict ANSI color override",
    ]
    for i, title in enumerate(titles, start=1):
        task = CodingTask(
            repository_id=repo.id,
            title=title,
            problem_statement=f"Implement {title} cleanly inside src/click/mod_{i}.py without breaking existing callers.",
            rationale=f"Extends capability {i} cleanly.",
            category=TaskCategory.FEATURE,
            difficulty=TaskDifficulty.MEDIUM,
            requirements=[
                TaskRequirement(
                    id="REQ-1",
                    title=title,
                    description=f"Deliver {title} in mod_{i}.",
                    acceptance_criteria=[f"feat_{i} behaves per specification"],
                    target_files=[f"src/click/mod_{i}.py"],
                )
            ],
            affected_paths=[f"src/click/mod_{i}.py"],
            constraints=["Preserve compatibility."],
            base_commit_sha=commit,
        )
        storage.save_task(task)
        sol = ReferenceSolution(
            task_id=task.id,
            repository_id=repo.id,
            summary=f"Update feat_{i} implementation in src/click/mod_{i}.py.",
            explanation="Clean additive change.",
            patches=[
                FilePatch(
                    path=f"src/click/mod_{i}.py",
                    operation=PatchOperation.MODIFY,
                    unified_diff=f"@@ -1,2 +1,3 @@\n def feat_{i}(val: str) -> str:\n+    val = val.strip()\n     return val\n",
                    lines_added=1,
                    lines_removed=0,
                )
            ],
            addressed_requirement_ids=["REQ-1"],
            patch_sha256="d" * 64,
            model_identifier="openai:gpt-4o",
        )
        storage.save_solution(sol)
        suite = TestSuite(
            task_id=task.id,
            repository_id=repo.id,
            solution_id=sol.id,
            framework=TestFramework.PYTEST,
            test_files={f"tests/test_feat_{i}.py": f"def test_feat_{i}_behavior():\n    assert True\n"},
            test_cases=[
                TestCaseSpec(
                    name=f"test_feat_{i}_behavior",
                    file_path=f"tests/test_feat_{i}.py",
                    target_requirement_id="REQ-1",
                    test_type="positive",
                    description=f"Verify {title}.",
                )
            ],
            syntax_validated=True,
            execution_status=ExecutionStatus.PENDING,
            is_independently_verified=False,
        )
        storage.save_test_suite(suite)

    packager = HarborPackagerService(cfg)
    packages = packager.package_batch(HarborBatchPackageRequest(repository_id=repo.id))
    assert len(packages) == 5
    assert all(p.validation.is_valid for p in packages)
    assert all(p.validation.patch_checked and p.validation.patch_applicable for p in packages)

    batch_zip = packager.export_batch_zip(packages)
    extract_dir = tmp_path / "extracted_bundle"
    with zipfile.ZipFile(io.BytesIO(batch_zip), "r") as zf:
        assert zf.testzip() is None
        zf.extractall(extract_dir)

    extracted_dirs = sorted(d for d in extract_dir.iterdir() if d.is_dir())
    assert len(extracted_dirs) == 5
    for pkg_dir in extracted_dirs:
        for req in (
            "instruction.md",
            "task.toml",
            "environment/Dockerfile",
            "solution/solve.sh",
            "solution/solution.patch",
            "tests/test.sh",
            "tests/fail_to_pass.json",
            "tests/pass_to_pass.json",
        ):
            assert (pkg_dir / req).is_file()
        parsed = tomllib.loads((pkg_dir / "task.toml").read_text(encoding="utf-8"))
        assert parsed["metadata"]["base_commit"] == commit
