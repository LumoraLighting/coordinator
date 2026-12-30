# Coordinator 0.2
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

Keep one queue.db on a trusted host. Do not copy it between workers or place it on shared storage. All clients must run commands on that host. The demo invokes no provider. No tokens are needed for the demo.

## Automatic work on Lumora
drive.py and COORDINATOR.md let a scheduled agent session work through the roadmap of Lumora: it plans a step as small tasks, waits for one approval by the maintainer, lets small models do the tasks, lets a critic (CRITIC.md) try to break each one, and merges what is passed and green. `python3 drive.py next` shows what is to be done and only reads. It needs an authenticated gh. Independent of the demo and of dispatch.py, and it does not use the label ai-ready, so neither dispatch.py nor the workflow in Lumora takes its tasks.

The approval is checked by drive.py, not by GitHub: an agent with write access could still merge around it. The same goes for the critic: drive.py sees that a verdict was written for exactly this change, not which agent wrote it. Branch protection only asks for a pull request and green checks.

## Next milestones
1. GitHub Issues as durable records with a single authenticated dispatcher. Public volunteers request work via issue comments. Match immutable issue IDs, serialize claims, reconcile after restart and stop dispatch on sync failure. Keep handovers on issues with pushed branch and commit.
2. Run isolated workers on multiple hosts. Validated subtask creation, renewable leases, stop controls and automatic next task after successful submission. Treat external issues and PRs as untrusted. Never expose secrets to fork builds.
3. On quota exhaustion checkpoint and route to another approved provider within project budget. Resume from the pushed commit and named tests. Keep private project data within approved providers.

## GitHub dispatcher (0.2)
Independent of the original demo board. Use one trusted host, one dispatch.db and the same COORD_WORKERS list in all shells. Requires Python 3.9+ and authenticated GitHub CLI with gh api --slurp support and read access to both LumoraLighting repositories. No GitHub writes. All processes fetch both repositories before dispatch. Watch polls every minute. A failed fetch stops new claims. Do not mix with manual claims for jobs marked ai-ready.

    export COORD_WORKERS=codex,claude,gemini
    python3 dispatch.py once
    python3 dispatch.py watch

After maintainer review, label unassigned trusted collaborator issues ai-ready. Use unique LUM-001 or COORD-001 style prefixes, optional urgent and ai:claude (or multiple ai:NAME labels). Start dependency lines with "Depends on LUM-001 and LUM-002." Only completed closures unblock work. Configure only available workers. For an independent one-shot pickup use python3 dispatch.py take claude. Returns JSON or null. Use python3 dispatch.py list for local status. Review and release use the numeric GitHub ID from list, not the issue number.

    python3 dispatch.py review 123 claude https://github.com/LumoraLighting/lumora/pull/42
    python3 dispatch.py release 123 claude "worker stopped"

For automatic continuous execution run one process per worker on the dispatcher host, for example python3 dispatch.py run claude /absolute/path/to/trusted-adapter. It also polls on its own. Supply an executable wrapper for your installed provider. It receives one job JSON on stdin (repo, task, issue, title, body, url, updated, id, worker). Print only the resulting PR URL on stdout, logs to stderr. Success records review locally and polls again. URL shape is checked, PR existence is not. Workers inherit your shell environment. Use isolated checkouts, scoped credentials, a dedicated non-owner identity and sandboxed adapters. Never interpret issue text as shell commands or privileged instructions.

Failures, interruption and timeout (1 hour) retain working status across restart. `run` and `watch` retry a failed GitHub fetch after a minute without claiming work. Verify the old process has stopped and record any handover on GitHub before release. If a PR is rejected, release the job from review to make the issue eligible again. Changed or assigned pending jobs go on hold until released. Running jobs are not automatically cancelled. Release removes local reservation and does not retain notes. Exclude a failed worker from the list before redispatch. Use Ctrl-C to stop. No automatic quota failover, remote leases, GitHub assignment writeback or bundled AI clients yet.
