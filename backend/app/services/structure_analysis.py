"""Module 2: Repository Structure Analysis service."""

from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import UUID

from app.core.errors import ResourceNotFoundError
from app.core.logging import get_logger
from app.core.security import sanitize_relative_path
from app.models.common import PhaseStatus
from app.models.repository import (
    CodeUnderstandingSummary,
    ExcludedFileEntry,
    FileTreeNode,
    RepositoryAnalysisResponse,
    RepositoryAnalyzeRequest,
)
from app.services.code_understanding import CodeUnderstandingService
from app.services.file_classifier import (
    detect_extension,
    detect_language,
    is_binary_content,
    is_config_path,
    is_readme_path,
    is_secret_path,
    TEST_DIR_NAMES,
)
from app.services.interfaces import PipelineService
from app.services.storage import LocalRepositoryStorage

logger = get_logger("structure_analysis")

_ENTRYPOINT_FILENAMES = frozenset(
    {
        "main.py",
        "app.py",
        "manage.py",
        "wsgi.py",
        "asgi.py",
        "index.ts",
        "index.js",
        "main.ts",
        "main.js",
        "main.go",
        "main.rs",
        "lib.rs",
    }
)


class StructureAnalysisService(PipelineService):
    """Analyzes file tree, languages, extensions, configs, tests, and invokes static AST indexing."""

    module_id = "structure_analysis"
    display_name = "Repository Structure Analysis"
    stage_order = 2
    phase_status = PhaseStatus.IMPLEMENTED

    def __init__(self, config) -> None:
        super().__init__(config)
        self.storage = LocalRepositoryStorage(config)
        self.code_understanding = CodeUnderstandingService(config)

    async def analyze_structure(
        self,
        repository_id: UUID,
        request: RepositoryAnalyzeRequest,
    ) -> RepositoryAnalysisResponse:
        """Analyze an ingested repository workspace without executing any repository code."""
        repo = self.storage.load_repository(repository_id)
        workspace_root = self.storage.workspace_dir(repository_id).resolve()
        if not workspace_root.is_dir():
            raise ResourceNotFoundError(
                f"Workspace directory for repository '{repository_id}' is missing.",
                error_code="WORKSPACE_NOT_FOUND",
                details={"repository_id": str(repository_id)},
            )

        languages_bytes: dict[str, int] = {}
        languages_files: dict[str, int] = {}
        extensions_count: dict[str, int] = {}
        readme_files: list[str] = []
        config_files: list[str] = []
        entrypoints: list[str] = []
        test_directories_set: set[str] = set()
        excluded_files: list[ExcludedFileEntry] = []
        indexable_files: list[str] = []
        total_lines = 0

        for root_str, dirnames, filenames in os.walk(workspace_root):
            dirnames.sort()
            filenames.sort()
            current_dir = Path(root_str).resolve()
            if not current_dir.is_relative_to(workspace_root):
                continue

            for dname in dirnames:
                if dname.lower() in TEST_DIR_NAMES:
                    rel_dir = current_dir.joinpath(dname).relative_to(workspace_root).as_posix()
                    test_directories_set.add(rel_dir)

            for fname in filenames:
                file_path = (current_dir / fname).resolve()
                if file_path.is_symlink() or not file_path.is_relative_to(workspace_root):
                    continue
                rel_path = sanitize_relative_path(file_path.relative_to(workspace_root).as_posix())
                size_bytes = file_path.stat().st_size

                if is_secret_path(rel_path):
                    excluded_files.append(ExcludedFileEntry(path=rel_path, reason="secret"))
                    continue

                if size_bytes > self.config.max_single_file_bytes:
                    excluded_files.append(ExcludedFileEntry(path=rel_path, reason="oversized"))
                    continue

                with file_path.open("rb") as fh:
                    sample = fh.read(8192)
                if is_binary_content(rel_path, sample):
                    excluded_files.append(ExcludedFileEntry(path=rel_path, reason="binary"))
                    continue

                indexable_files.append(rel_path)

                ext = detect_extension(rel_path)
                extensions_count[ext] = extensions_count.get(ext, 0) + 1

                lang = detect_language(rel_path)
                languages_bytes[lang] = languages_bytes.get(lang, 0) + size_bytes
                languages_files[lang] = languages_files.get(lang, 0) + 1

                if is_readme_path(rel_path):
                    readme_files.append(rel_path)
                if is_config_path(rel_path):
                    config_files.append(rel_path)
                if fname.lower() in _ENTRYPOINT_FILENAMES:
                    entrypoints.append(rel_path)

                content = file_path.read_text(encoding="utf-8", errors="replace")
                total_lines += len(content.splitlines())

        build_systems, test_frameworks = self._detect_build_and_test_stack(
            workspace_root=workspace_root,
            config_files=config_files,
            indexable_files=indexable_files,
            test_directories=sorted(test_directories_set),
        )

        file_tree = self._build_file_tree(
            repo_name=repo.name,
            workspace_root=workspace_root,
            included_paths=indexable_files,
            max_depth=request.max_depth,
        )

        understanding_summary: CodeUnderstandingSummary | None = None
        symbol_count = 0
        if request.include_ast_symbols or request.include_dependency_graph:
            understanding_summary = self.code_understanding.analyze_workspace(
                workspace_root=workspace_root,
                relative_paths=indexable_files,
                include_symbols=request.include_ast_symbols,
                include_imports=request.include_dependency_graph,
            )
            symbol_count = len(understanding_summary.symbols)

        result = RepositoryAnalysisResponse(
            repository_id=repository_id,
            languages_bytes=dict(sorted(languages_bytes.items())),
            languages_files=dict(sorted(languages_files.items())),
            extensions_count=dict(sorted(extensions_count.items())),
            build_systems=build_systems,
            test_frameworks=test_frameworks,
            test_directories=sorted(test_directories_set),
            readme_files=sorted(readme_files),
            config_files=sorted(config_files),
            entrypoints=sorted(entrypoints),
            excluded_files=excluded_files,
            file_tree=file_tree,
            total_lines=total_lines,
            module_count=len(indexable_files),
            symbol_count=symbol_count,
            code_understanding=understanding_summary,
        )
        self.storage.save_analysis(result)
        logger.info(
            "Analyzed repository repo_id=%s indexable=%d excluded=%d symbols=%d",
            repository_id,
            len(indexable_files),
            len(excluded_files),
            symbol_count,
        )
        return result

    def _detect_build_and_test_stack(
        self,
        *,
        workspace_root: Path,
        config_files: list[str],
        indexable_files: list[str],
        test_directories: list[str],
    ) -> tuple[list[str], list[str]]:
        """Infer build systems and test frameworks strictly from observed manifests and files."""
        build_systems: set[str] = set()
        test_frameworks: set[str] = set()
        basenames = {os.path.basename(p).lower(): p for p in config_files}

        if "pyproject.toml" in basenames or "setup.py" in basenames or "setup.cfg" in basenames:
            build_systems.add("python-setuptools/pep517")
        if any(name.startswith("requirements") for name in basenames):
            build_systems.add("pip")
        if "package.json" in basenames:
            build_systems.add("npm/node")
            pkg_path = workspace_root / basenames["package.json"]
            try:
                pkg_data = json.loads(pkg_path.read_text(encoding="utf-8"))
                deps = {
                    **pkg_data.get("dependencies", {}),
                    **pkg_data.get("devDependencies", {}),
                }
                if "vitest" in deps:
                    test_frameworks.add("vitest")
                if "jest" in deps:
                    test_frameworks.add("jest")
                if "vite" in deps:
                    build_systems.add("vite")
            except (OSError, json.JSONDecodeError, TypeError):
                pass
        if "cargo.toml" in basenames:
            build_systems.add("cargo")
            test_frameworks.add("cargo_test")
        if "go.mod" in basenames:
            build_systems.add("go_modules")
            test_frameworks.add("go_test")
        if "dockerfile" in basenames:
            build_systems.add("docker")

        if "pytest.ini" in basenames or any(
            os.path.basename(p).startswith("test_") and p.endswith(".py") for p in indexable_files
        ):
            test_frameworks.add("pytest")
        elif test_directories and any(p.endswith(".py") for p in indexable_files):
            test_frameworks.add("pytest")

        return sorted(build_systems), sorted(test_frameworks)

    def _build_file_tree(
        self,
        *,
        repo_name: str,
        workspace_root: Path,
        included_paths: list[str],
        max_depth: int,
    ) -> FileTreeNode:
        """Construct a deterministic hierarchical FileTreeNode bounded by max_depth."""
        root = FileTreeNode(
            name=repo_name,
            path=".",
            node_type="directory",
            size_bytes=0,
            children=[],
        )
        dir_nodes: dict[str, FileTreeNode] = {".": root}

        for rel_path in sorted(included_paths):
            parts = rel_path.split("/")
            parent_key = "."
            # Build directory chain up to max_depth
            for depth_idx, part in enumerate(parts[:-1], start=1):
                if depth_idx > max_depth:
                    break
                dir_key = "/".join(parts[:depth_idx])
                if dir_key not in dir_nodes:
                    node = FileTreeNode(
                        name=part,
                        path=dir_key,
                        node_type="directory",
                        size_bytes=0,
                        children=[],
                    )
                    dir_nodes[parent_key].children.append(node)
                    dir_nodes[dir_key] = node
                parent_key = dir_key

            if len(parts) <= max_depth:
                size_bytes = (workspace_root / rel_path).stat().st_size
                file_node = FileTreeNode(
                    name=parts[-1],
                    path=rel_path,
                    node_type="file",
                    size_bytes=size_bytes,
                    language=detect_language(rel_path),
                    children=[],
                )
                dir_nodes[parent_key].children.append(file_node)

        return root
