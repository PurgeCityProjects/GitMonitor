# Security policy

Git Monitor is currently a pre-release project. Only the latest qualified public release is intended to be supported when published. Do not install unofficial executables merely because they use a similar name.

Report security issues privately using GitHub's private vulnerability reporting for the official repository once enabled. If private reporting is not available, request a private contact channel without publishing exploit details or credentials in a public issue. Do not include private runner identifiers, tokens, or unredacted diagnostics.

The recommended restricted authentication mode uses user-scoped Windows Credential Manager and an allowlist of HTTPS GET endpoints. Configure the fine-grained token with only selected repositories and read-only Administration and Actions permissions. GitHub CLI is an optional compatibility mode with potentially broader credentials. No silent fallback is permitted. The phone feature is off by default; pairing is explicit, single-use, time-limited, rate-limited and revocable. Never expose it publicly or bypass certificate warnings.

Maintainers review source and build changes, run the automated test and package lifecycle suite, review security reports, and publish corrected release assets and checksums. See SIGNING.md for current signing status. No security audit or signature is a guarantee that an application is free from vulnerabilities.

Public alpha releases are explicitly not independently audited. The public repository should enable GitHub code scanning, secret scanning, push protection, dependency alerts where supported, and private vulnerability reporting. External security review is welcome; report findings through the private channel. Code signing establishes publisher/build provenance, not absence of vulnerabilities.
