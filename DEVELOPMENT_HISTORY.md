# Development and qualification history

Git Monitor's public baseline is consolidated after an initial alpha
development period. The original GPL license commit is retained, with the
cleaned application introduced in a single source-baseline commit. The
[archived development branch](https://github.com/PurgeCityProjects/GitMonitor/tree/archive/pre-clean-development)
preserves the earlier source commits and qualification lineage. This record preserves material engineering decisions,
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

### CodeQL result reconciliation

[Reconciled analysis 51006055187](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51006055187), source `6af8a8f7d3824ad1e287c7d600efa2e64391f793`: the first Python result was incorrectly reported as unscored because rule metadata resided outside the SARIF driver. Correctly resolved, it is one high-severity `py/insecure-protocol` result (7.5). The other three language results were empty. The [Windows qualification](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51006055247) independently passed 67/67 tests on that revision; no release was published.

Source review of the CodeQL rule's TLS model and application/tests found that the actual phone server already specifies a TLS 1.2 minimum both when generating and when reopening its identity. The negative hostname-verification test calls a default client TLS context without an explicit minimum; the CodeQL model assumes default client contexts may allow older TLS. The candidate correction specifies the minimum for the test clients, asserts the production server floor on creation/reopen, and adds live verified TLS 1.2 and supported TLS 1.3 handshakes. No alert was dismissed or query excluded. Exact alert-location access was not available through the connected API, so a new scan was required to confirm the correction.

## Clean baseline qualification

- [Final stabilization CodeQL analysis 51008492706](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51008492706), source `b642a15fa318498ec9b3bc8a61c99b787a6883d5`: all four language jobs completed with zero reported findings. The TLS result is no longer present; no security rule was excluded or alert dismissed.
- [Final stabilization Windows qualification 51008492631](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51008492631): 67/67 tests passed, including actual TLS handshakes, wrong-host/untrusted-certificate rejection, persistent phone trust, and installer upgrades with collision protection. The unpublished Setup digest was `9b753eae952664b306c2ea0d611c8714e2b2ee9a630a4c7d706602312c756cc6`.
- The clean public source commit uses the qualified candidate's application, installer, test, tool and workflow files without modification; only README, history and checklist were reconciled. Its parent is the original GPL license commit. Full earlier source remains reachable on the archive branch. Main's publication workflow must qualify its own exact source archive and artifact before any new installer is released.
- Repository administration, real-account/device acceptance, signing and independent human security review remain outstanding. The clean baseline is an unsigned public alpha, not a claim of audited or stable software.
