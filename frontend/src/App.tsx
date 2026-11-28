import { useCallback, useEffect, useState } from "react";
import { Layout, type NavSection } from "./components/Layout";
import { ErrorBanner } from "./components/ui";
import { ApiClientError, apiClient } from "./services/apiClient";
import type {
  BenchmarkReport,
  CodingTask,
  HarborEnvironmentStatus,
  HarborTaskPackage,
  HarborValidationReport,
  HealthResponse,
  ReferenceSolution,
  RegressionReport,
  Repository,
  RepositoryAnalysisResponse,
  TestFramework,
  TestSuite,
  ValidationResult,
} from "./types/api";
import { DashboardView } from "./views/DashboardView";
import { HarborView } from "./views/HarborView";
import { RegressionView } from "./views/RegressionView";
import { ReportsView } from "./views/ReportsView";
import { RepositoriesView } from "./views/RepositoriesView";
import { SettingsView } from "./views/SettingsView";
import { SolutionsView } from "./views/SolutionsView";
import { TasksView } from "./views/TasksView";
import { TestSuitesView } from "./views/TestSuitesView";
import { ValidationView } from "./views/ValidationView";

export default function App() {
  const [section, setSection] = useState<NavSection>("dashboard");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<string>("");

  const [analysis, setAnalysis] = useState<RepositoryAnalysisResponse | null>(null);
  const [tasks, setTasks] = useState<CodingTask[]>([]);
  const [solutions, setSolutions] = useState<ReferenceSolution[]>([]);
  const [testSuites, setTestSuites] = useState<TestSuite[]>([]);
  const [validations, setValidations] = useState<ValidationResult[]>([]);
  const [regressions, setRegressions] = useState<RegressionReport[]>([]);
  const [reports, setReports] = useState<BenchmarkReport[]>([]);
  const [harborPackages, setHarborPackages] = useState<HarborTaskPackage[]>([]);
  const [harborValidations, setHarborValidations] = useState<HarborValidationReport[]>([]);
  const [harborEnv, setHarborEnv] = useState<HarborEnvironmentStatus | null>(null);
  const [repoArtifactsLoading, setRepoArtifactsLoading] = useState(false);
  const [globalError, setGlobalError] = useState<ApiClientError | string | null>(null);
  const [analyzingFromDash, setAnalyzingFromDash] = useState(false);

  // Non-secret UI preferences (never persisted with secrets)
  const [compactMode, setCompactMode] = useState(false);
  const [defaultFramework, setDefaultFramework] = useState<TestFramework>("pytest");
  const [defaultTaskCount, setDefaultTaskCount] = useState(3);

  const loadCoreState = useCallback(async () => {
    setHealthLoading(true);
    setHealthError(null);
    setGlobalError(null);
    try {
      const [healthData, repoList, envStatus] = await Promise.all([
        apiClient.getHealth(),
        apiClient.listRepositories(),
        apiClient.getHarborEnvironment().catch(() => null),
      ]);
      setHealth(healthData);
      setRepositories(repoList);
      setHarborEnv(envStatus);
      setSelectedRepoId((prev) => {
        if (prev && repoList.some((r) => r.id === prev)) return prev;
        return repoList[0]?.id ?? "";
      });
    } catch (err) {
      setHealth(null);
      const msg = err instanceof Error ? err.message : "Backend API is unreachable";
      setHealthError(msg);
      setGlobalError(err instanceof ApiClientError ? err : msg);
    } finally {
      setHealthLoading(false);
    }
  }, []);

  const loadRepositoryArtifacts = useCallback(async (repoId: string) => {
    if (!repoId) {
      setAnalysis(null);
      setTasks([]);
      setSolutions([]);
      setTestSuites([]);
      setValidations([]);
      setRegressions([]);
      setReports([]);
      setHarborPackages([]);
      setHarborValidations([]);
      return;
    }
    setRepoArtifactsLoading(true);
    try {
      const [
        analysisMaybe,
        taskList,
        solutionList,
        suiteList,
        validationList,
        regressionList,
        reportList,
        pkgList,
        harborValList,
      ] = await Promise.all([
        apiClient.getRepositoryAnalysis(repoId).catch((err) => {
          if (err instanceof ApiClientError && err.status === 404) return null;
          throw err;
        }),
        apiClient.listTasks(repoId),
        apiClient.listSolutions(repoId),
        apiClient.listTestSuites(repoId),
        apiClient.listValidations(repoId),
        apiClient.listRegressions(repoId),
        apiClient.listReports(repoId),
        apiClient.listHarborPackages(repoId).catch(() => []),
        apiClient.listHarborValidations(repoId).catch(() => []),
      ]);
      setAnalysis(analysisMaybe);
      setTasks(taskList);
      setSolutions(solutionList);
      setTestSuites(suiteList);
      setValidations(validationList);
      setRegressions(regressionList);
      setReports(reportList);
      setHarborPackages(pkgList);
      setHarborValidations(harborValList);
    } catch (err) {
      setGlobalError(err instanceof ApiClientError ? err : "Failed to load repository artifacts");
    } finally {
      setRepoArtifactsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCoreState();
  }, [loadCoreState]);

  useEffect(() => {
    if (selectedRepoId) {
      void loadRepositoryArtifacts(selectedRepoId);
    } else {
      void loadRepositoryArtifacts("");
    }
  }, [selectedRepoId, loadRepositoryArtifacts]);

  const selectedRepo = repositories.find((r) => r.id === selectedRepoId) ?? null;

  const handleAnalyzeSelected = async () => {
    if (!selectedRepo) return;
    setAnalyzingFromDash(true);
    setGlobalError(null);
    try {
      const result = await apiClient.analyzeRepository(selectedRepo.id);
      setAnalysis(result);
      setSection("repositories");
    } catch (err) {
      setGlobalError(err instanceof ApiClientError ? err : "Analysis failed");
    } finally {
      setAnalyzingFromDash(false);
    }
  };

  return (
    <Layout
      activeSection={section}
      onNavigate={setSection}
      repositories={repositories}
      selectedRepoId={selectedRepoId}
      onSelectRepo={setSelectedRepoId}
      health={health}
      healthLoading={healthLoading}
      healthError={healthError}
      onRefresh={() => {
        void loadCoreState();
        if (selectedRepoId) void loadRepositoryArtifacts(selectedRepoId);
      }}
      compactMode={compactMode}
      onToggleCompactMode={() => setCompactMode((prev) => !prev)}
    >
      <ErrorBanner
        error={globalError}
        title="Backend Connection Notice"
        onDismiss={() => setGlobalError(null)}
      />

      {section === "dashboard" && (
        <DashboardView
          health={health}
          repositories={repositories}
          selectedRepo={selectedRepo}
          analysis={analysis}
          tasks={tasks}
          solutions={solutions}
          testSuites={testSuites}
          validations={validations}
          regressions={regressions}
          reports={reports}
          analyzing={analyzingFromDash}
          onAnalyzeSelected={() => void handleAnalyzeSelected()}
          onNavigate={setSection}
        />
      )}

      {section === "repositories" && (
        <RepositoriesView
          repositories={repositories}
          selectedRepo={selectedRepo}
          analysis={analysis}
          analysisLoading={repoArtifactsLoading}
          maxUploadBytes={
            typeof health?.configuration?.max_upload_bytes === "number"
              ? health.configuration.max_upload_bytes
              : undefined
          }
          onSelectRepo={setSelectedRepoId}
          onRepositoryUploaded={(repo) => {
            setRepositories((prev) => [repo, ...prev.filter((r) => r.id !== repo.id)]);
            setSelectedRepoId(repo.id);
          }}
          onAnalysisUpdated={setAnalysis}
        />
      )}

      {section === "tasks" && (
        <TasksView
          key={`tasks-${selectedRepoId || "none"}`}
          health={health}
          selectedRepo={selectedRepo}
          tasks={tasks}
          loading={repoArtifactsLoading}
          defaultTargetCount={defaultTaskCount}
          onTasksGenerated={(created) => {
            setTasks((prev) => [...created, ...prev]);
          }}
        />
      )}

      {section === "solutions" && (
        <SolutionsView
          key={`solutions-${selectedRepoId || "none"}`}
          health={health}
          selectedRepo={selectedRepo}
          tasks={tasks}
          solutions={solutions}
          loading={repoArtifactsLoading}
          onSolutionGenerated={(sol) => {
            setSolutions((prev) => [sol, ...prev]);
          }}
        />
      )}

      {section === "tests" && (
        <TestSuitesView
          key={`tests-${selectedRepoId || "none"}`}
          health={health}
          selectedRepo={selectedRepo}
          tasks={tasks}
          solutions={solutions}
          testSuites={testSuites}
          loading={repoArtifactsLoading}
          defaultFramework={defaultFramework}
          onTestSuiteGenerated={(suite) => {
            setTestSuites((prev) => [suite, ...prev]);
          }}
        />
      )}

      {section === "harbor" && (
        <HarborView
          key={`harbor-${selectedRepoId || "none"}`}
          selectedRepo={selectedRepo}
          tasks={tasks}
          solutions={solutions}
          testSuites={testSuites}
          packages={harborPackages}
          harborEnv={harborEnv}
          harborValidations={harborValidations}
          loading={repoArtifactsLoading}
          onPackageCreated={(pkg) => {
            setHarborPackages((prev) => [pkg, ...prev.filter((p) => p.id !== pkg.id)]);
          }}
          onPackagesBatchCreated={(pkgs) => {
            setHarborPackages((prev) => {
              const ids = new Set(pkgs.map((p) => p.id));
              return [...pkgs, ...prev.filter((p) => !ids.has(p.id))];
            });
          }}
          onValidationRecorded={(rep) => {
            setHarborValidations((prev) => [rep, ...prev]);
          }}
        />
      )}

      {section === "validation" && (
        <ValidationView
          key={`validation-${selectedRepoId || "none"}`}
          health={health}
          selectedRepo={selectedRepo}
          tasks={tasks}
          solutions={solutions}
          testSuites={testSuites}
          validations={validations}
          loading={repoArtifactsLoading}
          onValidationCreated={(res) => {
            setValidations((prev) => [res, ...prev]);
            setTestSuites((prev) =>
              prev.map((s) =>
                s.id === res.test_suite_id
                  ? {
                      ...s,
                      execution_status: res.solution_execution_status,
                      is_independently_verified: res.is_valid_task,
                    }
                  : s
              )
            );
          }}
        />
      )}

      {section === "regression" && (
        <RegressionView
          key={`regression-${selectedRepoId || "none"}`}
          health={health}
          selectedRepo={selectedRepo}
          tasks={tasks}
          solutions={solutions}
          regressions={regressions}
          loading={repoArtifactsLoading}
          onRegressionCreated={(rep) => {
            setRegressions((prev) => [rep, ...prev]);
          }}
        />
      )}

      {section === "reports" && (
        <ReportsView
          key={`reports-${selectedRepoId || "none"}`}
          selectedRepo={selectedRepo}
          validations={validations}
          regressions={regressions}
          reports={reports}
          loading={repoArtifactsLoading}
          onReportGenerated={(rep) => {
            setReports((prev) => [rep, ...prev]);
          }}
        />
      )}

      {section === "settings" && (
        <SettingsView
          health={health}
          compactMode={compactMode}
          onToggleCompactMode={() => setCompactMode((prev) => !prev)}
          defaultFramework={defaultFramework}
          onChangeDefaultFramework={setDefaultFramework}
          defaultTaskCount={defaultTaskCount}
          onChangeDefaultTaskCount={setDefaultTaskCount}
        />
      )}
    </Layout>
  );
}
