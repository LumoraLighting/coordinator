# Coordinator 0.1
Local prototype for multiple projects. Python 3.9+ with SQLite. GPL-3.0-only.
Run from this directory. On macOS use bash Start.command or run these commands manually.

    python3 coord.py init
    python3 coord.py serve

Open http://127.0.0.1:8765 on this host. The board is read-only. In another terminal try the following example on a disposable database.

    export COORD_DB="$(mktemp)"
    python3 coord.py init
    python3 coord.py next alice LUM
    python3 coord.py handover alice LUM-001 'branch feature/LUM-001 commit abc123, IDs done, test pending, next check rename'
    python3 coord.py next bob LUM
    python3 coord.py review bob LUM-001 'PR #1, tests passed'
    python3 coord.py history LUM-001
    unset COORD_DB

Run bash test.sh for isolated tests. Two expected refusals demonstrate locking and dependency checks.
Use add KEY "Title" [dependency] [priority] with lower numbers first, e.g. python3 coord.py add LUM-005 "Check output" LUM-004 2. One prerequisite per job in this prototype. Use claim NAME KEY for a particular job. Use rework NAME KEY "reason" to return a review to its author. Only record merged NAME KEY "merge URL" after Matias approves and GitHub actually merges. This records a local status only. Names are self-declared. No authentication or GitHub enforcement yet.

Keep one queue.db on a trusted host. Do not copy it between workers or place it on shared storage. All clients must run commands on that host. No provider is invoked. No tokens are needed for the demo.

## Next milestones
1. GitHub Issues as durable records with a single authenticated dispatcher. Public volunteers request work via issue comments. Match immutable issue IDs, serialize claims, reconcile after restart and stop dispatch on sync failure. Keep handovers on issues with pushed branch and commit.
2. Run isolated workers on multiple hosts. Validated subtask creation, renewable leases, stop controls and automatic next task after successful submission. Treat external issues and PRs as untrusted. Never expose secrets to fork builds.
3. On quota exhaustion checkpoint and route to another approved provider within project budget. Resume from the pushed commit and named tests. Keep private project data within approved providers.
