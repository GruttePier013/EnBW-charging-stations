# Security policy

## Supported versions

Only the latest release receives fixes. Update through HACS before you report a problem.

## Reporting a vulnerability

Please **don't open a public issue** for a security problem. Use GitHub's private reporting instead:
open the repository's *Security* tab and choose *Report a vulnerability*. If that is not available, open a
public issue that only says you want to report a security problem, without any details, and a private way
to talk will be arranged.

Useful to include: the version of the integration and of Home Assistant, what you found, and how to
reproduce it. This is a hobby project without a dedicated team, so an answer can take a while.

## What is sensitive in this integration

- **The EnBW API key.** Home Assistant stores it in the integration's configuration, and so it can appear in
  Home Assistant backups. It is only sent to EnBW, as a request header. The integration does not write it to
  the log, and the downloadable diagnostics mask it.
- **Locations.** The positions of tracked persons are only used inside Home Assistant. The diagnostics mask
  all coordinates and replace persons by `person_1`, `person_2`, …
- **Places you type** in the station search are sent to the Dutch PDOK address service; see *Privacy and
  security* in the [README](README.md#privacy-and-security).

## When you report an issue or share logs

- Never post your API key. Check logs and diagnostics before you attach them, even though the integration
  masks the key and the coordinates itself.
- Don't paste screenshots of the key from your browser's developer tools.
