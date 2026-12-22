# Development and qualification history

Git Monitor's public baseline is being consolidated after an initial alpha
development period. This record preserves material engineering decisions,
verified results and remaining limitations rather than presenting every
intermediate experiment as a supported release.

## Verified milestones

| Candidate | Evidence | Outcome |
| --- | --- | --- |
| a14 | [Public source import](https://github.com/PurgeCityProjects/GitMonitor/commit/4cee55fe820531193a3aabc646bde271a0a53cbc) | 45-file standalone source snapshot; approved compact UI with soft lavender menu and black text. |
| a14 | [Hosted build](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/50988758029) | 56/59 tests; hosted Windows phone directory protection failed closed; no installer published. |
| a15 | [Hosted build](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/50990212818) | 57/60; diagnostic identified an unexpected access grant; no installer published. |
| a16 | [Hosted build](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/50993588892) | 59/60; native protected directory creation passed; a foreign-origin POST response reset the connection; no installer published. |
| a17 | [Hosted build](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/50995698746) | 61/61; bounded HTTP body handling, native TLS, pairing, revocation and installer lifecycle passed. First unsigned public alpha. |
| a18 | [Hosted build](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/50998467102) | 64/64; native Credential Manager storage/isolation, safer new-install default, old settings compatibility, cached-data clearing and installer lifecycle passed. Documentation reconciled. |

a17 source: `14e61589b733d0c64d27e845d8153fca76163734`.
a18 source: `73795a92b9410c89361de6e0095de30327e69a31`.

The a17 unsigned installer SHA-256 was
`ae1cb48b6f7bcc8f444d955c711652bd8513842051d3d8e2cce270d8b4cb3349`;
the a18 unsigned installer SHA-256 was
`3f5accad35c01749288a2fee82e5496ff22252ff78966d22b83845bce7ade6b9`.
These are historical build identifiers, not recommendations to install old versions.

## First clean-baseline qualification

- [Stabilization build 51000021987](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51000021987), source `572f9913e4550a2503ac3b2ec8b09df03de8dedb`: 65/65 tests. Shared private-storage module, exact Windows ACL checks, loopback TLS, persistent phone revocation and synthetic a18-layout upgrade/collision checks passed. No public installer was created.
- The next source pass makes the ACL verification and trust-record lifecycle readable, removes repeated ACL logic, bounds trust-file reads and protects unrelated files when exclusive temporary-file creation fails. These changes passed [stabilization build 51001005845](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51001005845), source `2a59c4440246dcdcc5916381bee19b5641f03d68`: 67/67 tests, native HTTPS and trust restart/revocation, both installer upgrade layouts and new-module collision protection. Both historical public installer digests were independently matched against GitHub's release metadata.

## Stabilization and evidence policy

- Qualify further changes on a dedicated source branch without publishing
  intermediate installers.
- Preserve the validated compact display, secure authentication defaults,
  optional phone companion, and verified upgrade behavior.
- Consolidate duplicate code and separate security boundaries before the
  next official baseline.
- Record exact commit/run identities and outcomes. Retain development
  history separately from the cleaned-up baseline; do not falsify past results.
- Replace superseded public downloads only after the new exact-source
  release succeeds. Earlier downloaded copies cannot be recalled.
- Tests and initial static checks are not an independent security audit.
  Real-device acceptance, repository safeguards and code signing remain
  separate requirements; see RELEASE_CHECKLIST.md.

No private parent-repository history, personal settings or credentials are
included in this development record.

## Release authority separation

The unified Windows qualification workflow builds with read-only repository permission. The separate publication job receives only the four qualified artifacts, verifies their identities and checksums, and has write permission only on main. It neither checks out source nor executes the installer. Stabilization runs retain a short-lived qualification artifact without creating a release. This is defense in depth, not a signature or protection against a compromised maintainer.

## Qualification and automated security analysis

- [Unified Windows workflow 51001494934](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51001494934), source `cefc87d2005c8136a648163f4267792845102653`: 67/67 behavioral tests, installer checks, and successful four-file artifact handoff. The publication job was skipped on stabilization as designed. Its main-branch execution is still unverified.
- [Initial CodeQL analysis 51002299765](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51002299765), source `fadac5d42bddd30bdcd1b8a68828317b52c2bfac`: all four language jobs completed successfully. The initial summary reported zero findings for C#, JavaScript/TypeScript, and Actions; Python had one unscored result, not yet classified. No scored findings were reported. The summary has been strengthened to resolve SARIF metadata across tool components and report rule IDs without publishing source locations. Review the Python result before baseline promotion.
- Dependabot configuration groups weekly GitHub Actions updates. Repository setting activation, branch protection, secret scanning, private vulnerability reporting and signing remain separate tasks. Automated scans are not an independent human audit.
