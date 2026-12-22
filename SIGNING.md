# Code signing policy

**Current status: unsigned public alpha; SignPath Foundation application in preparation.** The current published release, [v0.1.0a19](https://github.com/PurgeCityProjects/GitMonitor/releases/tag/v0.1.0a19), is unsigned. No certificate, signed executable, approval or Foundation endorsement is claimed.

## Requested signing service

Subject to the Foundation's acceptance: Free code signing provided by [SignPath.io](https://signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

The eventual Authenticode publisher would be SignPath Foundation; product branding remains Purge City Projects / Git Monitor. Until acceptance and successful qualification, releases remain explicitly unsigned. Verify the published SHA-256 checksums and exact build provenance before installing; a checksum is not a publisher signature.

## Maintainer roles and release approval

The current repository administrator and project maintainer is [Renalynn217](https://github.com/Renalynn217). The following responsibilities apply to the proposed signing process:

- Authors/committers: the trusted maintainers of the official [Git Monitor repository](https://github.com/PurgeCityProjects/GitMonitor).
- Reviewers: trusted project maintainers review contributions from people without trusted committer status, including source, packaging and build changes.
- Approvers: authorized project maintainers designated to approve releases; every signing request requires explicit human approval. The project is maintained under the [Purge City Projects organization](https://github.com/PurgeCityProjects), whose [owners](https://github.com/orgs/PurgeCityProjects/people?query=role%3Aowner) oversee authorization.

All team members must use multi-factor authentication for GitHub and SignPath access. Actual team assignments, MFA and signing permissions must be confirmed before activating signing. Automated builds, tests and signing infrastructure do not replace human approval or an independent security review.

## Build and artifact scope

Official builds run on standard GitHub-hosted Windows runners in the public repository. Pinned actions build our own binaries from source, run behavioral and installer lifecycle tests, and publish exact source archives, checksums and build provenance. Only our own launcher and Setup binaries are within the requested signing scope. Python and GitHub CLI are not redistributed or signed by this project.

After acceptance, configure the approved SignPath trusted-build integration and enforce matching product name/version metadata for both executables. Sign the embedded launcher before finalizing and signing the outer installer. Verify Authenticode signatures and final checksums, retain exact-source provenance, and publish only after the required approval. Do not silently replace unsigned release files with different binaries.

## Privacy policy

See the [Privacy policy](PRIVACY.md), including the GitHub privacy statement and information on user-selected GitHub connections and optional local phone access. Git Monitor does not transfer telemetry or user data to a Purge City Projects service.

## Official downloads

[Download Git Monitor](https://github.com/PurgeCityProjects/GitMonitor/releases). The current a19 alpha is unsigned and has not undergone independent security certification. See [Security policy](SECURITY.md), [release qualification](RELEASE_CHECKLIST.md), and the [SignPath Foundation conditions](https://signpath.org/terms.html) for further details.
