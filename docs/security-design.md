# Security Design — RepoTask Forge AI

## 1. Threat Model

RepoTask Forge AI processes **untrusted source repositories** and executes **LLM-generated patches and tests**. Primary risks include:
1. Arbitrary code execution on the host via malicious `setup.py`, `Makefile`, `package.json` postinstall hooks, or test code.
2. Zip-slip / path traversal during archive extraction or patch application.
3. Resource exhaustion (zip bombs, fork bombs, infinite test loops, oversized payloads).
4. Secret leakage (`LLM_API_KEY`, host environment variables) into container runs, API responses, or logs.
5. SSRF or data exfiltration from inside test runners.

---

## 2. Mandatory Controls

### 2.1 Zero Host Execution (Container Isolation)
All repository builds and test executions MUST run inside ephemeral, hardened containers governed by `ContainerSandboxPolicy`:
- `allow_host_execution = False` (enforced by constructor invariant; setting `True` raises `SecurityPolicyError`).
- `--network=none` (disables all outbound/inbound network access to prevent exfiltration and SSRF).
- `--user=65534:65534` (unprivileged non-root execution).
- `--cap-drop=ALL` and `--security-opt=no-new-privileges:true`.
- `--read-only` root filesystem with bounded `noexec,nosuid` `/tmp` tmpfs.
- Resource limits: `--cpus`, `--memory`, `--pids-limit`, and hard execution timeouts (`5s–900s`).
- Clean environment injection: host `.env` secrets (including `LLM_API_KEY`) are **never** passed into sandbox containers.

### 2.2 Path Traversal Prevention
Every path stored in `RepositoryFile`, `TaskRequirement.target_files`, `CodingTask.affected_paths`, `FilePatch.path`, `TestCaseSpec.file_path`, `TestSuite.test_files`, and archive filenames passes through `sanitize_relative_path()`:
- Rejects empty/whitespace paths and ASCII control/null characters (`\x00-\x1f`, `\x7f`).
- Rejects leading `/` or `\` and UNC paths (`//host/share`).
- Rejects Windows drive prefixes (`C:...`).
- Rejects any `..` segment anywhere in the path.
- Normalizes separators to canonical POSIX relative paths.
- Phase 2 archive extraction will additionally reject symlinks/hardlinks pointing outside the repository root and verify resolved `Path.resolve().is_relative_to(repo_root)`.

### 2.3 Upload & Input Bounds
Configured via `AppConfig` and enforced by `validate_upload_limits()` and Pydantic field validators:
- `MAX_UPLOAD_BYTES` default: 50 MiB (`52,428,800` bytes).
- `MAX_FILES_PER_REPO` default: `5,000` files.
- `MAX_SINGLE_FILE_BYTES` default: 2 MiB (`2,097,152` bytes).
- Archive format allowlist: `.zip`, `.tar.gz`, `.tgz`, `.tar`.
- Git URL restriction: `https://` only (`git://`, `ssh://`, `file://` rejected).
- Strict Pydantic models (`extra="forbid"`) reject unknown fields across all endpoints.

### 2.4 Secret Protection
- `AppConfig.llm_api_key` uses `field(repr=False)` so it cannot leak in tracebacks or `repr()`.
- `mask_secret()` redacts keys in `/api/v1/health` and diagnostics (`<not-configured>` or `abc***xyz`).
- `.env` is listed in `.gitignore`.
