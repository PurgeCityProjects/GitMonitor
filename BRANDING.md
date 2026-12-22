# Official branding

Purge City Projects welcomes contributions, independent forks, modifications, and redistribution under GPL-3.0-only.

The Purge City Projects name and the official Git Monitor brand identify releases maintained or approved by Purge City Projects. Do not falsely imply that an independent or modified build is an official release, endorsed by us, or maintained by us. Use a distinct product identity for independent modified distributions where needed to avoid confusion. Genuine unmodified distributions may be described and redistributed accurately.

This policy does not remove GPL rights in the source code or GPL-covered artwork. Accurate attribution, truthful references, and other uses permitted by applicable law remain permitted. No additional trademark rights or endorsement are granted; this policy does not assert any trademark registration.

Collaborators can contribute through the official project's pull request process. Use of the official identity for an independently maintained release requires permission from Purge City Projects.


## Visual identity

Git Monitor uses the approved Purge City Projects application palette: deep purple (#170A28), lighter purple (#482960), raised purple (#512C70), lime outlines/focus (#B8F27A), pink headings/accent (#F39ACD), plum selections (#83346C), muted text (#DDCBE6) and white text (#FFFFFF). Hover/pressed fills use #8F3D77 and #713258. App-owned surfaces are never white. Use Segoe UI, clear labels, visible focus, and restrained accents. Reserve status colors for state: lime idle, red busy, gray offline/unknown; never rely on color alone.

The palette has one source of truth, git_monitor/theme.py. The Python UI and generated icon import it, and the build generates matching native WinForms color definitions. The product icon retains its Git-branch/activity motif in the brand palette. Native Windows file dialogs and title bars remain under system theme control. Check actual desktop appearance before a public release.
