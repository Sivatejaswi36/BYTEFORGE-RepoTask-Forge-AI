"""Extensible runtime registry mapping repository languages/test frameworks to container commands."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.errors import UnsupportedRuntimeError
from app.core.security import sanitize_relative_path
from app.models.common import TestFramework


@dataclass(frozen=True)
class RuntimeSpec:
    """Defines how a supported language/framework executes tests inside an isolated container."""

    runtime_id: str
    language: str
    default_image: str
    supported_frameworks: tuple[TestFramework, ...]

    def build_test_command(
        self,
        *,
        framework: TestFramework,
        test_paths: list[str] | None = None,
    ) -> tuple[str, ...]:
        """Build deterministic container test command without shell interpolation."""
        if framework not in self.supported_frameworks:
            raise UnsupportedRuntimeError(
                f"Test framework {framework.value!r} is not supported by runtime {self.runtime_id!r}.",
                details={"runtime_id": self.runtime_id, "framework": framework.value},
            )

        clean_paths = [sanitize_relative_path(p) for p in (test_paths or [])]
        if framework == TestFramework.PYTEST:
            base = ("python", "-m", "pytest", "-v", "-rA", "--tb=short")
            return base + tuple(clean_paths)
        if framework == TestFramework.UNITTEST:
            if clean_paths:
                return ("python", "-m", "unittest", "-v", *clean_paths)
            return ("python", "-m", "unittest", "discover", "-v")

        raise UnsupportedRuntimeError(
            f"No execution command registered for framework {framework.value!r}.",
            details={"framework": framework.value},
        )


class RuntimeRegistry:
    """Registry of supported container execution runtimes (Python in Phase 4; extensible)."""

    def __init__(self, default_python_image: str = "repotask-sandbox:base") -> None:
        self._runtimes: dict[str, RuntimeSpec] = {
            "python": RuntimeSpec(
                runtime_id="python",
                language="python",
                default_image=default_python_image,
                supported_frameworks=(TestFramework.PYTEST, TestFramework.UNITTEST),
            )
        }

    def list_supported_languages(self) -> list[str]:
        return sorted(self._runtimes.keys())

    def resolve(
        self,
        *,
        primary_language: str | None,
        framework: TestFramework | None = None,
    ) -> tuple[RuntimeSpec, TestFramework]:
        """Resolve a RuntimeSpec and TestFramework or fail loudly with UnsupportedRuntimeError."""
        lang = (primary_language or "").strip().lower()
        if lang not in self._runtimes:
            raise UnsupportedRuntimeError(
                (
                    f"Language {primary_language!r} is not supported for isolated container execution. "
                    f"Supported languages: {self.list_supported_languages()}."
                ),
                details={
                    "primary_language": primary_language,
                    "supported_languages": self.list_supported_languages(),
                },
            )

        spec = self._runtimes[lang]
        resolved_framework = framework or spec.supported_frameworks[0]
        if resolved_framework not in spec.supported_frameworks:
            raise UnsupportedRuntimeError(
                (
                    f"Framework {resolved_framework.value!r} is not supported for {lang!r}. "
                    f"Supported: {[f.value for f in spec.supported_frameworks]}."
                ),
                details={
                    "language": lang,
                    "framework": resolved_framework.value,
                },
            )
        return spec, resolved_framework
