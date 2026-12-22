# Code signing policy

Status: **public unsigned alpha; SignPath Foundation application planned, not accepted yet.** No certificate or Foundation endorsement is claimed. The first qualified public alpha, v0.1.0a17, is unsigned. Unsigned releases are clearly identified; users may decline to install them. Verify SHA-256 checksums and source provenance before running any release.

Official release builds are intended to run only on standard GitHub-hosted Windows runners in the public PurgeCityProjects/GitMonitor repository. The build uses pinned action revisions, builds our own binaries from source, runs tests, and publishes the exact versioned artifacts. Once signing is approved, replace unsigned publication with the signed release and its corresponding checksums. The project does not redistribute or sign third-party Python or GitHub CLI executables.

The project intends to request free code signing through SignPath.io with a certificate by SignPath Foundation after a qualifying public release. The eventual signed publisher would be SignPath Foundation, while product branding remains Purge City Projects. No signing submission is enabled until the Foundation accepts the project and its artifact configuration. Both the embedded launcher and outer Setup executable must be covered; maintain consistent product name and version metadata and verify Authenticode signatures and final checksums.

Roles: trusted Purge City Projects committers maintain the source and build scripts; trusted maintainers review proposed changes from other contributors; authorized organization owners act as human signing approvers. Confirm actual membership, MFA, review controls, and approver assignment before enrolling. The relevant organization is https://github.com/PurgeCityProjects. Every signing request must have human approval. See https://signpath.org/terms.html and https://docs.signpath.io/trusted-build-systems/github for the provider requirements.

Privacy: see PRIVACY.md. No project telemetry or data transfer to a Purge City Projects service. GitHub access is limited to user-selected monitoring or discovery.
