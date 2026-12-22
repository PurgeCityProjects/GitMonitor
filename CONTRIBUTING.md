# Contributing

All contributions are welcome. Submit focused changes through pull requests. Describe the intended behavior, tests, and any security or privacy impact. Contributions to this project are offered under GPL-3.0-only. Only contribute code or assets you have the right to license; disclose third-party sources and license obligations.

Read [ARCHITECTURE.md](ARCHITECTURE.md) for module responsibilities, data flow and security boundaries. Run the standard library tests and the Windows package build before proposing runtime or installer changes. Include regression coverage for changed behavior; use synthetic credentials, fixture repositories and isolated temporary directories, never live secrets. Do not submit machine-specific paths, credentials, personal settings, generated executables, build directories or obsolete implementations. Maintain one polling worker, bounded read-only provider requests, exact installation ownership, and clean shutdown. Review is required for changes proposed by contributors who are not trusted committers.

Official branding is described in BRANDING.md. Official releases and updates are free; voluntary Patreon support may be offered separately without restricting GPL rights.
