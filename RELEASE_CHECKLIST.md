# Release qualification

The official standalone repository is https://github.com/PurgeCityProjects/GitMonitor. No private history, workstation configuration or credentials are part of its source.

## Verified public alpha baseline: v0.1.0a17

Evidence: [hosted Windows qualification and publication](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/50995698746), commit `14e61589b733d0c64d27e845d8153fca76163734`, December 22, 2026.

- [x] 61 automated behavioral tests; runtime closure and initial static privacy checks.
- [x] Read-only endpoint, timeout, cancellation, stale status, permission rejection, HTTPS and phone-trust persistence/revocation regressions.
- [x] Fresh install, same-version repair, upgrade/settings retention, rollback, path/ownership validation and uninstall with unrelated files preserved.
- [x] Public repository hosted Windows build, exact source archive, checksums and build provenance.
- [x] Unsigned alpha published with GPLv3 source, privacy and signing disclosures.

These receipts apply to a17 only. Every changed runtime or installer must pass the public workflow before a newer version is published. Static checks and tests do not establish that software is vulnerability-free.

## Qualified successor: v0.1.0a18

[Hosted qualification](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/50998467102) passed 64 tests, including native Credential Manager roundtrip and isolation using synthetic credentials, default-mode migration, cached-data invalidation, and installer lifecycle checks.

## Outstanding trust and release-readiness work

- [ ] Real selected-repository restricted-token access and denied/expired token behavior; synthetic native Credential Manager integration passed in a18.
- [ ] Normal non-elevated Windows installation, actual account access to two independent runner inventories, offline behavior, desktop controls and clean shutdown.
- [ ] Real phone acceptance: CA installation, local HTTPS, pairing, restart, revocation and retirement; do not replace an existing trusted companion until acceptance.
- [ ] Confirm free repository code scanning, secret scanning, push protection, dependency alerts where supported, and private vulnerability reporting.
- [ ] Verify maintainer roles, MFA, protected release branch/review controls, and provenance requirements.
- [ ] Apply to SignPath Foundation after a qualifying public release; confirm acceptance before claiming signing, sign both launcher and Setup, verify signatures and checksums.
- [ ] Complete security-sensitive source review, resolve substantiated release-blocking findings, improve module readability and obtain independent human review before claiming an audited stable release.

Independent human review is welcome after source publication. Public alpha status and unsigned binaries must remain transparent; code signing alone is not an audit. No paid services or private workstation changes are needed for this checklist.

## For each new release

Check the exact source revision, version, test outcomes, package integrity, source archive, checksum, release notes, documentation and signature status. Record newly completed acceptance evidence with its version and run link; leave unverified items unchecked. Never skip failing security checks simply to publish.

### Release pipeline isolation

- [x] Unified read-only build and artifact handoff passed on stabilization ([51001494934](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51001494934)); publisher skipped as required.
- [ ] Verify the separate main-only publisher against the final baseline, including exact artifact names, checksum and provenance checks.
- [ ] Confirm repository-level branch/ruleset protections and vulnerability reporting; source workflow permissions do not substitute for those settings.

### Automated security analysis

- [x] Initial CodeQL workflow executed all four language analyses ([51002299765](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51002299765)).
- [x] Resolve the high-severity Python TLS protocol result (`py/insecure-protocol`): [rescan 51008492706](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51008492706) reported zero findings in all four languages; [Windows 51008492631](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51008492631) passed 67/67 tests with explicit TLS floors and handshake coverage. No suppression.
- [ ] Confirm Dependabot operation on the final main branch; source configuration alone does not establish activation.

### Clean public source baseline

- [x] Preserve historical public development on `archive/pre-clean-development` and record exact source/run identities in DEVELOPMENT_HISTORY.md.
- [x] Qualify the stabilization candidate `b642a15fa318498ec9b3bc8a61c99b787a6883d5`: 67 tests passed; zero CodeQL findings across four languages.
- [ ] Confirm clean main publication against its exact source revision and asset hashes.
- [ ] Retire superseded a17/a18 downloadable releases only after the replacement succeeds; retain their historical evidence.
