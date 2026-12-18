# Security

OpenPnID runs on your own computer: the dashboard listens on `127.0.0.1` (this computer only) unless you start it with
`--host` (a team server: use it with `--auth`). The program sends your project nowhere and loads nothing from the internet:
the pictures of the drawings are the SVGs exported by draw.io desktop on your computer. It is not
designed or certified to perform safety functions or to control a plant (see the README).

## How the dashboard is meant to be used

- **One person, this computer.** By default the dashboard listens on `127.0.0.1` and has no login. It answers only requests
  sent to its own address (`127.0.0.1`, `localhost`, `[::1]` with its port) and refuses a request that comes from another site
  open in the same browser; it never shows its pages inside a frame of another site.
- **A small team, a trusted network.** `openpnid web --host 0.0.0.0 --auth` asks for a login. Put it behind a reverse proxy with
  HTTPS (the password crosses the network as typed) and declare the proxy's name with `--allowed-host`. A user who can log in
  sees every project of that dashboard; the permissions are about writing, per project. For confidential projects of
  different clients, run separate dashboards. An address of the network without `--auth` is refused unless you start it with
  `--network-without-login`.
- **An AI assistant** works through the operations of the program, which apply the rules (it proposes and never confirms, never
  chooses a tag, asks before removing anything). These are **rules of the application, not an isolation**: an assistant that
  can also run commands in a terminal of your computer can change the files outside them.

The help has the details, chapter *Known limits*.

## Reporting a problem

A problem of security — a way to read or change files outside the project, to run code through a project file, to reach the
dashboard from another computer when it should not be reachable — goes **by e-mail to info@15p.solutions**, not in a public
issue. Reports are kept private until a fix is released, and longer if you ask. Write the version (`openpnid --version`), the system, and how to reproduce it. You will get an answer within a week; the
fix is released as soon as it is ready, and the report is credited in the changelog if you wish.

## Supported versions

Only the latest release gets fixes while OpenPnID is a preview (before 1.0).
