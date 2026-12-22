# Git Monitor architecture

Git Monitor is a local Windows desktop application with an optional private-LAN read-only phone interface. The runtime uses Python's standard library and Tk, with small Windows native integrations. The installer and launcher are C#/.NET Framework. The public repository is the source of truth.

## Data flow

```text
SettingsDialog / MonitorWindow (ui.py)
    | validated settings, one queued request
    v
Worker (worker.py) --> Collector (monitor.py) --> GitHub adapter (github.py)
    |                     |                        | restricted HTTPS GET
    |                     |                        | or explicit gh CLI mode
    |<------- verified snapshots and errors -------|
    v
Desktop renderer --> optional Companion / Feed --> HTTPS phone dashboard
```

The worker owns collection; the mobile companion consumes the desktop snapshot and never polls GitHub. The UI owns rendering and settings changes. Generation numbers reject results from earlier configurations. Unavailable or incomplete data must not look idle. Credential changes clear cached runner data rather than carrying it across accounts.

## Source map

| Path | Responsibility |
| --- | --- |
| git_monitor/__main__.py | Entry point, singleton, settings load and startup |
| git_monitor/config.py | Validated non-secret settings, atomic persistence, backwards compatibility |
| git_monitor/github.py | Allowlisted provider requests, budgets, CLI discovery/download, release metadata |
| git_monitor/monitor.py | Inventory reconciliation, exact job identity, transitions and alerts |
| git_monitor/worker.py | Single request worker, cancellation and result delivery |
| git_monitor/ui.py | Desktop monitor and configuration dialogs |
| git_monitor/theme.py, icon.py | Shared visual identity and procedural assets |
| git_monitor/windows.py | Native desktop integration and scoped Credential Manager operations |
| git_monitor/mobile_monitor.py | Private network selection, HTTPS, pairing, feed and HTTP routes |
| git_monitor/mobile_storage.py | Shared path validation, protected directory creation and private file ownership/ACL verification |
| git_monitor/mobile_tls_windows.py | Native CNG RSA generation/signing and fixed certificate encoding |
| git_monitor/mobile_trust.py | Hashed phone verifier and atomic trust record |
| git_monitor/mobile_web/ | Local PWA; offline shell only, no cached private status |
| packaging/ | C# launcher, setup, ownership manifest, shortcuts and transaction tests |
| tools/ | Native build, icon verification and static source checks |
| tests/ | Synthetic provider fixtures, behavior, security and loopback integration tests |

## Trust boundaries and limitations

- Restricted credentials: enter in the local masked dialog; store in user-scoped Windows Credential Manager; use only HTTPS GET requests to allowlisted GitHub API endpoints. No automatic fallback. Format checks do not establish token permissions; the user selects the minimum scopes.
- CLI compatibility: an explicitly selected trusted CLI may hold broader permissions. Inherited CI tokens are excluded. The official CLI controls its own credential storage. Trust the installed Python, PATH, CLI and local OS account.
- Phone: off by default; private LAN only, explicit pairing, secure cookies and revocation. Local CA installation is optional and requires a trust decision. Strict file ownership/access rules protect keys and verifiers. Browser, network and OS compromise are outside the application's protection.
- Installation: local user installation; fixed owned payload and path checks, checksum receipts, rollback and separate settings. Receipts check consistency, not publisher authenticity. Do not treat local receipts as signed proof. Do not elevate the installer unnecessarily.
- Updates: official release metadata only; opens the release page rather than executing unsigned code. Release checksums detect corruption; code signing and independent security review remain separate requirements.
- No telemetry or project-hosted data service. GitHub and the user's browser have their own privacy policies. A same-user malicious process or administrator can access or alter local data; Credential Manager does not isolate software running as that same user.

## Maintenance rules

Keep provider operations read-only, avoid duplicate collectors, do not introduce unnecessary dependencies, preserve the approved compact UI, and keep the package ownership list and build payload synchronized. Refactor one boundary at a time with focused tests. Do not change credentials, installed data or deployment paths in order to make tests pass. See CONTRIBUTING.md and RELEASE_CHECKLIST.md.

## Release pipeline

`.github/workflows/release-build.yml` owns both stabilization and public qualification. The build job reads source and produces exactly four handoff files (Setup, source archive, checksums, BUILD metadata) with read-only repository permissions. The main-only publisher has narrowly scoped write access, does not check out or execute application source, and revalidates the handoff. The stabilization branch never publishes installers to Releases.
