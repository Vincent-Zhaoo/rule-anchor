# Contributing

RuleAnchor separates file operations from preference analysis. The Hook reads
rules, and the manager saves approved changes. Capture and Review determine which
changes to propose. The [design](docs/DESIGN.md) explains this division, and the
[architecture](docs/ARCHITECTURE.md) follows the implementation.

Changes begin with the relevant functions in `rulelib.py`, `inject.py` and
`manage_rules.py`, their tests and the three Skills. The runtime uses Python 3.8+,
Bash and the standard library. Optional tiktoken uses existing local data, without
downloads during Hook execution. A database or background service would require a
specific need that the current files cannot meet.

A regression test needs to fail for the defect under repair. For example, a stale
proposal test must detect application of the old proposal, rather than fail first
on an unrelated import. Existing guarantees include retaining `--file` sources,
checking proposal revisions, preserving used IDs, taking snapshots before
replacement and writing atomically. A shared helper is useful only when the actual
execution calls it.

Users retain the final decision over their rules. Ordinary changes require
confirmation. Rules granting more autonomy require the existing risk explanation
and separate exact-phrase confirmation, after which they may be saved. Users also
control `max_chars`, including values above 10,000. Changes to these decisions
require an explicit product decision.

## Checks

On Linux with user systemd, the suites run serially with memory limits:

```bash
systemd-run --user --scope -p MemoryMax=1G -p MemorySwapMax=0 python3 -m unittest discover -v
systemd-run --user --scope -p MemoryMax=1G -p MemorySwapMax=0 python3 scripts/check_release.py
systemd-run --user --scope -p MemoryMax=1G -p MemorySwapMax=0 python3 scripts/check_mutations.py
systemd-run --user --scope -p MemoryMax=2G -p MemorySwapMax=0 python3 scripts/test_claude_integration.py
systemd-run --user --scope -p MemoryMax=2G -p MemorySwapMax=0 python3 scripts/test_codex_integration.py
python3 scripts/build_release.py
```

The Python commands can run directly on macOS, Windows or systems without user
systemd. The release checker compiles Python and validates Bash, JSON, manifests
and local links. Mutation checks inject selected defects into disposable copies.
Client integration requires the installed client and uses a local API fixture
with isolated settings. It checks plugin loading and the contents of requests;
real-model experiments follow a separate [protocol](docs/research/long-session-protocol.md)
and require an explicit cost plan.

## Documentation and patches

The two homepages describe the same commands, features and limits. Explanations
start with the concrete problem, show how the implementation handles it and state
its limits. Calculations and implementation details belong in the corresponding
documents listed in the [migration record](docs/release/2026-11-08-documentation-migration.md).

A patch distinguishes behavior changes from refactoring and records the checks
actually run. The changelog retains untested cases as untested, and bilingual
rule templates use corresponding IDs.

User rules and history remain outside the checkout. Reproducers use synthetic
input so patches and release archives can exclude community source data, private
conversations, credentials and personal configuration.
