# Security Design & Audit Controls — RepoTask Forge AI

## Core Security Invariants

1. **Untrusted Repository Quarantine:** All uploaded repository files, AI-generated patches, and AI-generated tests are treated as untrusted input.
2. **Zero Host Execution:** Uploaded or generated code is **never** executed directly on the host OS. `ContainerSandboxPolicy(allow_host_execution=False)` is enforced at initialization; if Docker is missing or unreachable, the platform fails loudly with `503 SANDBOX_RUNTIME_UNAVAILABLE` and never falls back to host execution.
3. **Container Hardening (`DockerContainerExecutor`):**
   - `--network=none` (disables outbound/inbound network access)
   - `--user=65534:65534` (unprivileged non-root execution)
   - `--cap-drop=ALL` and `--security-opt=no-new-privileges:true`
   - `--read-only` root filesystem with `noexec,nosuid` `/tmp` tmpfs
   - Strict `--cpus`, `--memory`, `--pids-limit`, and hard timeout (`docker rm -f` cleanup)
   - `validate_workspace_mount()` blocks mounting filesystem roots, user home directories, or sensitive directories (`.ssh`, `.aws`, `.gnupg`, `etc`, `windows`, `system32`)
   - Sensitive env var patterns (`API_KEY`, `SECRET`, `TOKEN`, `PASSWORD`, `CREDENTIAL`, `AWS_`) are blocked from container env injection.
4. **ZIP Upload & Path Traversal Defenses:**
   - `sanitize_relative_path()` blocks `..` traversal, absolute POSIX/Windows paths, UNC paths, drive prefixes, and control/null bytes.
   - `RepositoryIngestionService` rejects non-`.zip` uploads, encrypted ZIP entries, Unix symlinks, special device/FIFO entries, oversized single files, file count overflows, and streaming decompressed zip bombs exceeding `max_upload_bytes`.
   - Extracted paths are verified with `Path.resolve().is_relative_to(workspace_root)` before writing.
5. **Secret Protection:**
   - `file_classifier.is_secret_path()` excludes `.env`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`, `credentials.json`, and `secrets.*` from static indexing, LLM prompt context (`RepositoryContextBuilder`), and temporary container staging (`IsolatedWorkspaceManager`).
   - `AppConfig.llm_api_key` uses `field(repr=False)` and is masked via `mask_secret()` in `/api/v1/health`.
   - Frontend never embeds LLM API keys and never stores secrets in `localStorage`.
6. **Original Repository Immutability:** `SolutionGenerationService` writes patches to `solutions/<id>.json`, and `IsolatedWorkspaceManager` applies diffs only inside ephemeral `tempfile.mkdtemp()` copies cleaned up in `finally`.
