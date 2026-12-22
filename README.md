# Git Monitor — Purge City Projects

Your runners. At a glance.

**Public alpha project.** This source revision is 0.1.0a19. Download only published, qualified versions from the [official releases page](https://github.com/PurgeCityProjects/GitMonitor/releases). Releases are currently unsigned and have not undergone an independent security audit. A free, local, compact Windows utility for monitoring selected GitHub repositories' self-hosted Actions runners. It does not require another hosted service or a running browser dashboard.

## Features

- Automatically discover registered runners in selected repositories; no fixed runner count or project names.
- Purge City Projects' deep purple, pink and lime-green interface and matching application icon.
- Neon-green idle, red busy, gray offline/unknown, with explicit status text. A busy runner links only to a verified executing job.
- Compact job tags (leading [ABC:BUILD] tags in job names are supported), aliases, adjustable columns and refresh interval.
- Draggable, always-on-top window and short original Ledger chirps for observed job completions, with retro pew, Windows system sounds and mute options.
- Optional repository discovery; no organization-wide monitoring unless the user selects those repositories.
- One cancellable refresh worker, bounded read-only requests and child-process cleanup on close.
- Recommended fine-grained token mode: Windows Credential Manager, direct read-only HTTPS, no CLI account fallback. Existing GitHub CLI sign-in is also supported.
- Configuration is local JSON; it contains repository names and preferences, not authentication tokens.

## Using the compact monitor

The floating window has no top menu or title bar. Green means the registered runner is online and idle; red means it is busy; gray means offline or unknown. **Click a busy runner to open its actual executing GitHub Actions job page** in your default browser. If GitHub has not yet exposed a verified assignment, the click requests a refresh instead of opening a guessed job. Drag the lights to move the window; right-click anywhere for the **Purge City Projects** menu, including Refresh, Setup / display options, Always on top, Phone access, updates and Close.

The floating monitor uses the original compact glowing status-light layout, including fixed-width 12-character text columns. The right-click menu uses black Segoe UI text on a soft lavender background, darker lavender selection, readable muted disabled items and a bold publisher heading. Its size is independent of the runner display. Longer runner names and process tags wrap vertically instead of expanding the window. The full settings window retains its larger readable layout. Drag to reposition it, click a confirmed busy light to open its job, and right-click anywhere in the monitor for refresh, setup, always-on-top, updates and close. Right-click → **Runner nicknames** to give each registered runner a familiar display name. The changes take effect immediately on the desktop and enabled phone companion, with no extra GitHub request. A blank nickname restores the registered name. Nicknames do not affect runner routing, repository access or job tags.

### Name your work with process tags

Tags make it possible to tell which task is executing without opening GitHub. Add a leading `[PROJECT:ACTION]` tag to the workflow's `name:` in its GitHub Actions YAML, or to an individual job's `name:`:

```yaml
name: "[APP:BUILD] Build the application"
jobs:
  publish:
    name: "[APP:DEPLOY] Publish the application"
    runs-on: self-hosted
    steps:
      - run: echo "Publishing"
```

The busy light displays `APP:DEPLOY` for the executing job. A valid job tag takes precedence over the workflow tag; otherwise the monitor derives a short label from the actual job/workflow name. Use 2–3 ASCII letters or digits before the colon and 2–6 after it (10 characters maximum). Tags are visual identifiers, not `runs-on` routing labels, and they do not start or change workflows. Queued/unassigned jobs never supply a verified busy link.

### Completion sounds

Ledger chirps are the default. Open **Setup / display options → Display options & aliases** to preview success and failure cues, switch to retro pew or Windows system sounds, or turn off completion sounds. Previous mute settings are preserved. The chirps are synthesized locally from project source; no recording, audio download or additional dependency is needed.

### Optional phone access

Right-click → **Phone access** to enable a read-only local HTTPS companion on your private Wi-Fi. It uses the same verified desktop snapshot, not another GitHub poller. See [Phone access guide](MOBILE.md) for certificate installation, pairing, remembered phones, revocation and home-screen installation. Phone access is disabled by default.

## Connect securely

**Default for new installations: restricted token.** In Setup, choose Restricted token (recommended). Existing installations retain their chosen authentication mode; settings from before restricted mode existed retain CLI authentication. The browser opens GitHub's fine-grained personal access token form. Choose an expiration date and the resource owner, select only the repositories to monitor, grant repository **Administration: read-only** and **Actions: read-only**, and leave other permissions unset except required Metadata. Paste the token into the masked local application prompt, not a website, chat, settings file or terminal command. Save settings to activate restricted mode. Windows Credential Manager stores the credential for the current Windows account and this settings directory. The application checks the fine-grained token format, not the granted permission set; verify the scopes on GitHub. One fine-grained token covers one resource owner; organizational approval or repository-admin rights may be required. Discovery may be limited; use Add repository for repositories explicitly granted to the token. Expiration or missing access fails closed. Forget token removes the local credential; revoke it separately at https://github.com/settings/personal-access-tokens. Changing or forgetting the active restricted credential invalidates previously collected desktop and phone data. A connected phone updates on its next refresh.

**Alternative: GitHub CLI.** Existing users retain their selected CLI account. Browser login is convenient and may grant broader permissions than this monitor needs. GitHub CLI normally uses the system credential store, but may fall back to plaintext storage if that store is unavailable. Use its authentication status to verify credential storage, and prefer restricted mode for least privilege. Git Monitor ignores inherited CI token variables in CLI mode. Restricted mode never switches silently to CLI, and does not need CLI installed.

## Install the Windows package

The x64 Windows Setup executable includes Git Monitor, its launcher, its icon and its Python source runtime. It does not bundle Python or GitHub CLI. Install Python 3.10+ with Tk separately. The desktop application's first-run connection dialog can guide you through installing the official GitHub CLI only if you choose CLI mode. The installer does not require administrator elevation or install a service.

1. Obtain **GitMonitor-Setup.exe** and **SHA256SUMS.txt** from the same [official release](https://github.com/PurgeCityProjects/GitMonitor/releases). In PowerShell, run `Get-FileHash -Algorithm SHA256 -LiteralPath .\GitMonitor-Setup.exe` and compare the entire result to the published checksum. An unsigned executable may trigger a Windows warning; a matching checksum checks download integrity, not publisher identity or freedom from vulnerabilities. If you are not comfortable with an unsigned alpha, do not run it. Open Setup and choose the installation folder, separate settings folder, and your trusted Python installation's pythonw.exe. The Start menu shortcut is included; desktop and sign-in shortcuts are optional.
2. Choose Install / repair / update. Open Git Monitor from Start. To pin it, right-click the Start menu entry and select Pin to taskbar.
3. The first launch opens a centered setup window. Select **Restricted token (recommended)** and follow the steps in Connect securely above. To use an existing configured account, choose Refresh connection. For the optional CLI mode, deliberately choose GitHub CLI sign-in and follow the browser flow. If CLI is not detected, the application offers a verified portable download or lets you locate a trusted copy. Select repositories with checkboxes or Add by name, then choose Start monitoring.
4. To repair this version or uninstall, reopen the same Setup executable and select the existing installation folder. Uninstall removes only verified package files and matching shortcuts. Settings, GitHub credentials, unrelated files and locally edited package files are preserved. Unpin a taskbar pin manually if desired.

Keep the original Setup executable for removal. This alpha supports same-package repair and explicit in-place updates of intact installations, preserving the existing runtime configuration and shortcuts. Locally modified or unknown payloads are refused, and failed writes are rolled back. The public alpha package is unsigned. Verify the checksum for the exact release before installing. See the [Code signing policy](SIGNING.md) for signing status.

## Build the Windows package

From the source directory on x64 Windows with .NET Framework 4.x and Python with Tk:

    .\tools\build_windows.ps1 -Python (Get-Command python.exe).Source -OutputDirectory .\dist

The output directory must be empty. The build runs isolated install, repair, uninstall and shortcut tests before emitting Setup and a SHA-256 checksum. No Python packages or paid services are required.

## Run from source

Requirements: Windows 10/11 and Python 3.10 or later with Tk. Restricted mode needs no GitHub CLI; CLI mode uses the official GitHub CLI (gh). Existing CLI authentication is reused in CLI mode. Install prerequisites from their official sites. No pip packages are required.

In PowerShell from this directory:

    python -B -m git_monitor --config-dir .\data

Configure the recommended restricted token in the application. If you intentionally choose the alternative CLI mode, the official CLI browser sign-in is available from Setup; `gh auth status --hostname github.com` lets you inspect that account and credential storage.

Right-click the monitor and choose Setup / display options to discover and select up to 12 repositories. Search the list or add a repository by name. Display options and runner aliases are optional. To generate the icon before opening, create data and run:

    New-Item -ItemType Directory -Force .\data | Out-Null
    python -B -m git_monitor.icon .\data\git-monitor.ico

The default configuration directory, when --config-dir is not supplied, is the user's LocalAppData/PurgeCityProjects/GitMonitor. A portable directory on another drive is supported.

## License and privacy

Git Monitor is free, community-supported software licensed under [GPL v3](LICENSE). No payment or subscription is required. See [NOTICE](NOTICE.md), [official branding](BRANDING.md), [privacy policy](PRIVACY.md), [security policy](https://github.com/PurgeCityProjects/GitMonitor/blob/main/SECURITY.md), [contributing](https://github.com/PurgeCityProjects/GitMonitor/blob/main/CONTRIBUTING.md), and the [Code signing policy](SIGNING.md).

## Code signing policy

**Requested service, subject to acceptance:** Free code signing provided by [SignPath.io](https://signpath.io/), certificate by [SignPath Foundation](https://signpath.org/). Git Monitor's current a19 downloads are unsigned; the Foundation has not approved the project and no certificate, signature, or endorsement is claimed. See the [Code signing policy](SIGNING.md) for the proposed signing roles, build verification and approval requirements, and the [Privacy policy](PRIVACY.md) for data handling.

## GitHub access and privacy

Repository access alone does not guarantee permission to list self-hosted runners. The signed-in identity must have permission to read the Actions runner inventory and workflow runs/jobs in each selected repository. A permission error or incomplete response is treated as unknown, not idle. Monitoring and discovery issue only allowlisted GET requests to GitHub.com using the selected authentication mode; they do not create, cancel, rerun or modify workflows or runner registrations. The separate, user-initiated sign-in action runs the CLI's official browser authentication. Restricted credentials belong to Windows Credential Manager; CLI authentication and storage belong to GitHub CLI. No tokens are written to settings, telemetry, or diagnostics. Use a trusted official GitHub CLI installation. Git Monitor checks absolute PATH entries and standard Windows installation locations, or a user-selected executable; it does not search the current working directory.

Only currently executing, identity-matched jobs receive a clickable URL. Completion alerts apply to jobs observed while the monitor is running. This avoids replaying old completion sounds. Large inventories or many simultaneous jobs may exceed bounded per-refresh work, in which case a confirmed busy light may lack a link.

## Development

    python -B -m unittest discover -s tests -v

The runtime is a small, standard-library Python package. The source tree includes only active modules, tests, documentation, and the generated-icon source. No workstation paths, personal repository names, local service configuration, installation backups, or private integration code are included.

The consolidated a19 candidate passed [67 behavioral tests and Windows installer lifecycle qualification](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51008492631), with [zero findings in the Python, C#, JavaScript/TypeScript and Actions CodeQL analyses](https://github.com/PurgeCityProjects/GitMonitor/actions/runs/51008492706). These results apply to the qualified stabilization source; automated tests and static analysis are not independent certification. The public baseline retains the GPL license and the complete [development and qualification history](DEVELOPMENT_HISTORY.md). See the [release checklist](https://github.com/PurgeCityProjects/GitMonitor/blob/main/RELEASE_CHECKLIST.md) for remaining acceptance and security work, and the [architecture guide](https://github.com/PurgeCityProjects/GitMonitor/blob/main/ARCHITECTURE.md) for module boundaries.

## Updates

Git Monitor checks the official public releases after startup and at most once every six hours while running. The right-click Update item becomes available when a newer eligible release is found. Alpha users can receive alpha releases; stable users only receive stable releases. Unsigned releases are never downloaded and executed automatically. The item opens the official release page. Signed unattended installation is not enabled until the signing identity and upgrade transaction are qualified.
