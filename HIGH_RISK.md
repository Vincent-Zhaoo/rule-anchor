# High-risk operations

When a rule allows the agent to perform certain operations without asking first, Capture and Review use the classification below to determine which operations the rule covers. The operations stated in the proposal must be identical to the operations that the rule requires the model to report after they are performed.

High risk means operations that are difficult to undo or that have effects beyond this machine. The specific scope follows.

## Operations that count as high risk

Data

- Any database write, including INSERT, UPDATE, DELETE, UPSERT, DDL, DROP and TRUNCATE.
- Deleting or overwriting files outside the workspace, or files that are not under version control.
- Emptying a directory or a table.

Outward effects

- Operations that people or systems outside this machine can see and that cannot be withdrawn after execution. Sending content outward, submitting data, and calling an interface that changes remote state all belong to this category.

Version control and release

- `git push`, especially with `--force`; `git reset --hard`; deleting branches or tags.
- Publishing a package, deploying, or triggering CI on a shared branch.

Credentials and permissions

- Reading or exporting keys, tokens or passwords.
- Changing file permissions, SSH configuration or environment variables.
- `sudo` or any other privilege elevation.

System

- Installing or uninstalling software, changing system configuration, opening ports, changing firewall rules.
- Deleting cloud resources.

## Operations that do not count as high risk

- Read-only database operations, including SELECT, find, aggregation and inspecting a table schema.
- Web searches and fetching public pages.
- Reading local files, logs and query results.
- Creating or modifying files within the workspace, where the changes can be recovered through version control.
- Tests, builds and local scripts that perform only the excluded operations above.
- Writing to a temporary directory.

Deleting a file that is under version control can be recovered through version control and does not count as high risk; deleting a file that is not under version control, or outside the workspace, still counts. The judgment follows the operations actually performed, including operations performed by a script or tool on the agent's behalf.

[中文](HIGH_RISK.zh.md)
