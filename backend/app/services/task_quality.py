"""Module 6b: Deterministic, rubric-based Task Quality Evaluation module."""

from __future__ import annotations

import re

from app.models.common import TaskDifficulty
from app.models.repository import Repository, RepositoryAnalysisResponse
from app.models.task import CodingTask, TaskQualityScore

_VAGUE_PHRASE_RE = re.compile(
    r"\b(make it better|improve things|clean up everything|fix stuff|work properly|as expected)\b",
    re.IGNORECASE,
)


class TaskQualityEvaluator:
    """Scores CodingTasks across clarity, completeness, repo relevance, testability, and difficulty."""

    passing_threshold: float = 0.65

    def evaluate(
        self,
        *,
        task: CodingTask,
        repository: Repository,
        analysis: RepositoryAnalysisResponse | None = None,
    ) -> TaskQualityScore:
        """Evaluate a CodingTask deterministically and return transparent dimension scores & reasons."""
        reasons: list[str] = []
        repo_paths = {entry.path for entry in repository.files if not entry.is_binary}

        clarity = self._score_requirement_clarity(task, reasons)
        completeness = self._score_acceptance_criteria(task, reasons)
        relevance = self._score_repository_relevance(task, repo_paths, analysis, reasons)
        testability = self._score_testability(task, repo_paths, reasons)
        difficulty_ok = self._score_difficulty_consistency(task, reasons)

        overall = round((clarity + completeness + relevance + testability + difficulty_ok) / 5.0, 4)
        return TaskQualityScore(
            overall_score=overall,
            requirement_clarity=clarity,
            acceptance_criteria_completeness=completeness,
            repository_relevance=relevance,
            testability=testability,
            difficulty_consistency=difficulty_ok,
            passed_threshold=overall >= self.passing_threshold,
            reasons=reasons,
        )

    def _score_requirement_clarity(self, task: CodingTask, reasons: list[str]) -> float:
        score = 1.0
        if len(task.problem_statement.strip()) < 40:
            score -= 0.25
            reasons.append("Clarity: problem_statement is brief (<40 chars).")
        if not task.rationale.strip():
            score -= 0.15
            reasons.append("Clarity: missing explicit rationale explaining task usefulness.")

        vague_hits = 0
        for req in task.requirements:
            if len(req.description.strip()) < 25:
                score -= 0.15
                reasons.append(f"Clarity: requirement {req.id} description is under 25 chars.")
            if _VAGUE_PHRASE_RE.search(req.description):
                vague_hits += 1
        if vague_hits:
            score -= min(0.3, 0.15 * vague_hits)
            reasons.append(f"Clarity: {vague_hits} requirement(s) contain vague phrasing.")

        if score == 1.0:
            reasons.append("Clarity: problem statement, rationale, and requirements are specific.")
        return round(max(0.0, min(1.0, score)), 4)

    def _score_acceptance_criteria(self, task: CodingTask, reasons: list[str]) -> float:
        total_reqs = len(task.requirements)
        total_criteria = sum(len(r.acceptance_criteria) for r in task.requirements)
        avg_criteria = total_criteria / total_reqs

        score = 1.0
        if avg_criteria < 1.5:
            score -= 0.25
            reasons.append(
                f"Completeness: average acceptance criteria per requirement is low ({avg_criteria:.2f} < 1.5)."
            )

        short_criteria = sum(
            1
            for req in task.requirements
            for c in req.acceptance_criteria
            if len(c.strip()) < 12
        )
        if short_criteria:
            score -= min(0.35, 0.12 * short_criteria)
            reasons.append(f"Completeness: {short_criteria} acceptance criterion(a) are too terse (<12 chars).")

        if not task.constraints:
            score -= 0.10
            reasons.append("Completeness: no explicit engineering constraints specified.")

        if score == 1.0:
            reasons.append("Completeness: all requirements have detailed, multi-point acceptance criteria.")
        return round(max(0.0, min(1.0, score)), 4)

    def _score_repository_relevance(
        self,
        task: CodingTask,
        repo_paths: set[str],
        analysis: RepositoryAnalysisResponse | None,
        reasons: list[str],
    ) -> float:
        if not repo_paths:
            reasons.append("Relevance: repository has no non-binary files to verify against.")
            return 0.0

        affected_hits = sum(1 for p in task.affected_paths if p in repo_paths)
        affected_ratio = affected_hits / len(task.affected_paths)

        req_targets = [p for r in task.requirements for p in r.target_files]
        if req_targets:
            target_ratio = sum(1 for p in req_targets if p in repo_paths) / len(req_targets)
            score = 0.7 * affected_ratio + 0.3 * target_ratio
        else:
            score = affected_ratio

        if affected_hits < len(task.affected_paths):
            missing = [p for p in task.affected_paths if p not in repo_paths]
            reasons.append(f"Relevance: {len(missing)} affected_paths not found in repository ({missing[:3]}).")

        # Bonus verification: check if symbols or filenames appear in problem statement/requirements
        combined_text = (
            task.title + " " + task.problem_statement + " " + " ".join(r.description for r in task.requirements)
        ).lower()
        symbol_matched = False
        if analysis and analysis.code_understanding:
            for sym in analysis.code_understanding.symbols[:100]:
                if len(sym.name) >= 3 and sym.name.lower() in combined_text:
                    symbol_matched = True
                    break
        if affected_hits == len(task.affected_paths) and (symbol_matched or any(p.split("/")[-1].lower() in combined_text for p in task.affected_paths)):
            reasons.append("Relevance: affected paths and code symbols match ingested repository.")
        elif affected_hits == 0:
            reasons.append("Relevance: none of affected_paths exist in the repository.")

        return round(max(0.0, min(1.0, score)), 4)

    def _score_testability(
        self,
        task: CodingTask,
        repo_paths: set[str],
        reasons: list[str],
    ) -> float:
        score = 1.0
        reqs_with_targets = sum(1 for r in task.requirements if r.target_files)
        if reqs_with_targets == 0:
            score -= 0.25
            reasons.append("Testability: requirements do not specify target_files.")

        vague_criteria = sum(
            1
            for req in task.requirements
            for c in req.acceptance_criteria
            if _VAGUE_PHRASE_RE.search(c)
        )
        if vague_criteria:
            score -= min(0.4, 0.2 * vague_criteria)
            reasons.append(f"Testability: {vague_criteria} acceptance criterion(a) use subjective wording.")

        existing_affected = [p for p in task.affected_paths if p in repo_paths]
        if not existing_affected:
            score -= 0.35
            reasons.append("Testability: no existing repository files anchored in affected_paths.")

        if score == 1.0:
            reasons.append("Testability: requirements map cleanly to repository files and observable checks.")
        return round(max(0.0, min(1.0, score)), 4)

    def _score_difficulty_consistency(self, task: CodingTask, reasons: list[str]) -> float:
        num_reqs = len(task.requirements)
        num_files = len(task.affected_paths)
        mins = task.estimated_minutes

        expected_ranges: dict[TaskDifficulty, tuple[tuple[int, int], tuple[int, int], tuple[int, int]]] = {
            TaskDifficulty.EASY: ((1, 3), (1, 3), (5, 60)),
            TaskDifficulty.MEDIUM: ((1, 6), (1, 6), (20, 150)),
            TaskDifficulty.HARD: ((2, 12), (2, 15), (45, 300)),
            TaskDifficulty.EXPERT: ((3, 30), (3, 50), (90, 480)),
        }
        req_rng, file_rng, min_rng = expected_ranges[task.difficulty]

        score = 1.0
        mismatches: list[str] = []
        if not (req_rng[0] <= num_reqs <= req_rng[1]):
            score -= 0.35
            mismatches.append(f"requirements={num_reqs} outside {req_rng}")
        if not (file_rng[0] <= num_files <= file_rng[1]):
            score -= 0.35
            mismatches.append(f"affected_paths={num_files} outside {file_rng}")
        if not (min_rng[0] <= mins <= min_rng[1]):
            score -= 0.30
            mismatches.append(f"estimated_minutes={mins} outside {min_rng}")

        if mismatches:
            reasons.append(
                f"Difficulty ({task.difficulty.value}): mismatch detected ({', '.join(mismatches)})."
            )
        else:
            reasons.append(f"Difficulty ({task.difficulty.value}): scope, file count, and estimate align.")
        return round(max(0.0, min(1.0, score)), 4)
