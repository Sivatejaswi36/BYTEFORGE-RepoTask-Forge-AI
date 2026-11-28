"""Version 1 REST API router."""

from fastapi import APIRouter

from app.api.v1 import (
    harbor,
    regression,
    reports,
    repositories,
    solutions,
    system,
    tasks,
    tests,
    validation,
)

router = APIRouter(prefix="/v1")
router.include_router(system.router)
router.include_router(repositories.router)
router.include_router(tasks.router)
router.include_router(solutions.router)
router.include_router(tests.router)
router.include_router(validation.router)
router.include_router(regression.router)
router.include_router(reports.router)
router.include_router(harbor.router)
