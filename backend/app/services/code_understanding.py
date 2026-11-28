"""Module 3: Static Source Code Understanding service (never executes repository code)."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

from app.core.logging import get_logger
from app.models.common import PhaseStatus
from app.models.repository import (
    CodeSymbol,
    CodeUnderstandingSummary,
    FileImport,
    FileParseError,
)
from app.services.file_classifier import detect_language
from app.services.interfaces import PipelineService
from app.services.storage import LocalRepositoryStorage

logger = get_logger("code_understanding")

_JS_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:(?P<names>\{[^}]+\}|[A-Za-z0-9_$*,\s]+)\s+from\s+)?['"](?P<mod>[^'"]+)['"]""",
    re.MULTILINE,
)
_JS_REQUIRE_RE = re.compile(
    r"""require\(\s*['"](?P<mod>[^'"]+)['"]\s*\)""",
)
_JS_CLASS_RE = re.compile(
    r"""^\s*(?:export\s+(?:default\s+)?)?class\s+(?P<name>[A-Za-z_$][A-Za-z0-9_$]*)""",
    re.MULTILINE,
)
_JS_FUNC_RE = re.compile(
    r"""^\s*(?:export\s+(?:default\s+)?)?(?P<async>async\s+)?function\s+(?P<name>[A-Za-z_$][A-Za-z0-9_$]*)\s*\((?P<params>[^)]*)\)""",
    re.MULTILINE,
)
_JS_ARROW_EXPORT_RE = re.compile(
    r"""^\s*export\s+const\s+(?P<name>[A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?P<async>async\s+)?\((?P<params>[^)]*)\)\s*(?::[^=]+)?=>""",
    re.MULTILINE,
)


@dataclass(frozen=True)
class CodeContextSummary:
    """Structured AST & dependency summary consumed by downstream AI generators."""

    repository_id: UUID
    indexed_files: int
    symbols: list[str] = field(default_factory=list)
    dependency_edges: list[tuple[str, str]] = field(default_factory=list)
    parse_errors: list[FileParseError] = field(default_factory=list)


class CodeUnderstandingService(PipelineService):
    """Extracts AST symbols, imports, and graceful parse diagnostics without executing code."""

    module_id = "code_understanding"
    display_name = "Source Code Understanding"
    stage_order = 3
    phase_status = PhaseStatus.IMPLEMENTED

    def __init__(self, config) -> None:
        super().__init__(config)
        self.storage = LocalRepositoryStorage(config)

    async def build_code_context(self, repository_id: UUID) -> CodeContextSummary:
        """Build a CodeContextSummary for an already-ingested repository."""
        repo = self.storage.load_repository(repository_id)
        workspace_root = self.storage.workspace_dir(repository_id).resolve()
        paths = [entry.path for entry in repo.files if not entry.is_binary]
        summary = self.analyze_workspace(
            workspace_root=workspace_root,
            relative_paths=paths,
            include_symbols=True,
            include_imports=True,
        )
        return CodeContextSummary(
            repository_id=repository_id,
            indexed_files=summary.analyzed_files,
            symbols=[f"{s.file_path}:{s.kind}:{s.name}" for s in summary.symbols],
            dependency_edges=[(imp.file_path, imp.module) for imp in summary.imports],
            parse_errors=summary.parse_errors,
        )

    def analyze_workspace(
        self,
        *,
        workspace_root: Path,
        relative_paths: list[str],
        include_symbols: bool = True,
        include_imports: bool = True,
    ) -> CodeUnderstandingSummary:
        """Statically parse supported source files inside workspace_root."""
        symbols: list[CodeSymbol] = []
        imports: list[FileImport] = []
        parse_errors: list[FileParseError] = []
        unsupported_files: list[str] = []
        analyzed_count = 0

        for rel_path in sorted(relative_paths):
            file_path = (workspace_root / rel_path).resolve()
            if not file_path.is_file() or not file_path.is_relative_to(workspace_root):
                continue

            language = detect_language(rel_path)
            if language not in {"python", "javascript", "typescript"}:
                unsupported_files.append(rel_path)
                continue

            try:
                source = file_path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError) as exc:
                parse_errors.append(
                    FileParseError(
                        file_path=rel_path,
                        language=language,
                        error_type=type(exc).__name__,
                        message=str(exc)[:400],
                    )
                )
                continue

            analyzed_count += 1
            if language == "python":
                file_syms, file_imps, err = self._parse_python(
                    rel_path=rel_path,
                    source=source,
                    include_symbols=include_symbols,
                    include_imports=include_imports,
                )
            else:
                file_syms, file_imps, err = self._parse_js_ts(
                    rel_path=rel_path,
                    source=source,
                    include_symbols=include_symbols,
                    include_imports=include_imports,
                )

            symbols.extend(file_syms)
            imports.extend(file_imps)
            if err is not None:
                parse_errors.append(err)

        return CodeUnderstandingSummary(
            analyzed_files=analyzed_count,
            symbols=symbols,
            imports=imports,
            parse_errors=parse_errors,
            unsupported_files=unsupported_files,
        )

    def _parse_python(
        self,
        *,
        rel_path: str,
        source: str,
        include_symbols: bool,
        include_imports: bool,
    ) -> tuple[list[CodeSymbol], list[FileImport], FileParseError | None]:
        """Parse Python AST safely without executing module code."""
        try:
            tree = ast.parse(source, filename=rel_path)
        except (SyntaxError, ValueError, RecursionError) as exc:
            logger.warning("Python AST parse error in %s: %s", rel_path, exc)
            return (
                [],
                [],
                FileParseError(
                    file_path=rel_path,
                    language="python",
                    error_type=type(exc).__name__,
                    message=str(exc)[:400],
                ),
            )

        symbols: list[CodeSymbol] = []
        imports: list[FileImport] = []

        for node in tree.body:
            if include_imports and isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(
                        FileImport(
                            file_path=rel_path,
                            module=alias.name,
                            names=[alias.asname or alias.name],
                            line_number=node.lineno,
                        )
                    )
            elif include_imports and isinstance(node, ast.ImportFrom):
                mod_name = ("." * node.level) + (node.module or "")
                imports.append(
                    FileImport(
                        file_path=rel_path,
                        module=mod_name or ".",
                        names=[alias.name for alias in node.names],
                        line_number=node.lineno,
                    )
                )
            elif include_symbols and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "async_function" if isinstance(node, ast.AsyncFunctionDef) else "function"
                symbols.append(
                    CodeSymbol(
                        name=node.name,
                        kind=kind,
                        file_path=rel_path,
                        line_number=node.lineno,
                        end_line=getattr(node, "end_lineno", None),
                        parameters=[arg.arg for arg in node.args.args],
                    )
                )
            elif include_symbols and isinstance(node, ast.ClassDef):
                symbols.append(
                    CodeSymbol(
                        name=node.name,
                        kind="class",
                        file_path=rel_path,
                        line_number=node.lineno,
                        end_line=getattr(node, "end_lineno", None),
                    )
                )
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        symbols.append(
                            CodeSymbol(
                                name=child.name,
                                kind="method",
                                file_path=rel_path,
                                line_number=child.lineno,
                                end_line=getattr(child, "end_lineno", None),
                                parent_name=node.name,
                                parameters=[arg.arg for arg in child.args.args],
                            )
                        )

        return symbols, imports, None

    def _parse_js_ts(
        self,
        *,
        rel_path: str,
        source: str,
        include_symbols: bool,
        include_imports: bool,
    ) -> tuple[list[CodeSymbol], list[FileImport], FileParseError | None]:
        """Statically extract top-level classes, functions, and imports from JS/TS files."""
        symbols: list[CodeSymbol] = []
        imports: list[FileImport] = []

        def line_at(offset: int) -> int:
            return source.count("\n", 0, offset) + 1

        if include_imports:
            for match in _JS_IMPORT_RE.finditer(source):
                raw_names = (match.group("names") or "").strip("{} \t\n")
                names = [n.strip() for n in raw_names.split(",") if n.strip()] if raw_names else []
                imports.append(
                    FileImport(
                        file_path=rel_path,
                        module=match.group("mod"),
                        names=names,
                        line_number=line_at(match.start()),
                    )
                )
            for match in _JS_REQUIRE_RE.finditer(source):
                imports.append(
                    FileImport(
                        file_path=rel_path,
                        module=match.group("mod"),
                        names=[],
                        line_number=line_at(match.start()),
                    )
                )

        if include_symbols:
            for match in _JS_CLASS_RE.finditer(source):
                symbols.append(
                    CodeSymbol(
                        name=match.group("name"),
                        kind="class",
                        file_path=rel_path,
                        line_number=line_at(match.start()),
                    )
                )
            for match in _JS_FUNC_RE.finditer(source):
                params = [p.strip().split(":")[0].strip() for p in match.group("params").split(",") if p.strip()]
                symbols.append(
                    CodeSymbol(
                        name=match.group("name"),
                        kind="async_function" if match.group("async") else "function",
                        file_path=rel_path,
                        line_number=line_at(match.start()),
                        parameters=params,
                    )
                )
            for match in _JS_ARROW_EXPORT_RE.finditer(source):
                params = [p.strip().split(":")[0].strip() for p in match.group("params").split(",") if p.strip()]
                symbols.append(
                    CodeSymbol(
                        name=match.group("name"),
                        kind="async_function" if match.group("async") else "function",
                        file_path=rel_path,
                        line_number=line_at(match.start()),
                        parameters=params,
                    )
                )

        return symbols, imports, None
