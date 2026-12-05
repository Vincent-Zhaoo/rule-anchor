# README content and documentation changes

This record describes the documentation changes made on 2026-11-08. Material
from the initial README was assigned to the relevant documents, and explanatory
prose was edited to follow its style. The plugin remained at v0.1.0. Runtime
code, Hooks, manifests, Skills and rule-template text were outside that change.

## Original text

`git log --all -- README.md` found no commits. The complete 327-line text was
recovered as `README.original.md` and also found in the unreferenced Git blob
`f57037aca4065684dda0d489b25386fe5b21145f`. Its SHA-256 was
`0c24feffb8118dde844d80dc568082c0a3cd28b309f083fcd03b4820c00826dc`.

Copies and hashes of the existing Markdown and source files were saved outside
the repository before editing. The complete original remains in that backup.
The temporary root-level copy was removed after its bytes matched the backup;
neither current homepage was overwritten with it. The full old draft was not
added to public docs, and no checkout, reset or other Git history change occurred.

## Where the content went

| Initial README topic | Maintained document | Treatment |
| --- | --- | --- |
| Why preferences need reminders; the roles of system instructions, CLAUDE.md / AGENTS.md and memory | [Design](../DESIGN.md) | The document retains the proposed division of responsibilities without assigning one instruction hierarchy to all clients. |
| Three components, two layers; confirmation and user autonomy | [Design](../DESIGN.md) | The document explains why execution and analysis are separate and retains the confirmation requirements. |
| Context processing, information position and instruction salience | [Theory](../research/theory.md) | The existing note adds autoregressive context use and primary references, with published findings separate from the product hypothesis. |
| Hook, files, proposals, revision, history, sessions and failures | [Architecture](../ARCHITECTURE.md) | The document describes the implemented functions and their limits. |
| Rule-size estimates, input costs, caching, context capacity and rework | [Costs](../costs.md) | The existing file retains the calculations and states their assumptions. |
| Original 20-task/40-request writing study | [Historical writing experiment](../research/initial-readme-writing-experiment.md) | The document retains the reported method, summary and limits. Later rerun values remain in their own record. |
| Community and rule-block research | [Existing report](../research/2026-11-06-rule-experiment.md) | The report retains methods, samples, results, failed mocks and rating limits, with personal paths removed. |
| Installation, editing, configuration, import and rollback | [English usage](../usage.md) / [中文说明](../usage.zh.md) | The existing usage references continue to describe these operations. |
| Compatibility and test scope | [Architecture](../ARCHITECTURE.md#compatibility-and-verification), [dated RC report](2026-11-07-rc-report.md) | The documents distinguish the tested baseline, historical results and checks not yet run. |
| Template choice and rule quality | [Template explanation](../../templates/README.md) | The page retains the packs and describes their evidence and possible side effects. |

Theory and Costs already existed and were expanded in place, so no second
`THEORY.md` or `COST.md` was created. At this stage, configuration was documented
in usage and compatibility in Architecture. The research index linked the
records, while their result tables remained in the research documents.

## Old statements that needed qualification

The original explanation treated distance-related attention decay too broadly.
Theory instead described how information use can vary with position, without
assuming a universally monotonic attention curve. The system-prompt snapshot
claim and old Codex/DeepSeek configuration examples were left out of installation
instructions because those behaviors had not been verified in this work.

The injection description was changed from all rules to the rules selected
within budget. The old 115-test figure remained historical, while the RC report
recorded the later 149-test run and environment. Packaging followed the public-path
builder instead of the old `git archive` suggestion. Exact tiktoken counts,
always-uncached billing, hidden transcripts and automatic subagent inheritance
were not asserted for the current implementation.

The cost example was recomputed under its original assumptions. The $0.0178
input increment was 3.82% of the old $0.46562 bill and 3.68% of the new $0.48342
bill; the old discussion had used those denominators interchangeably. Window
and fixed-budget examples consistently used floor for whole turns. The
break-even table consequently used 58.8% / 29.4% / 14.7% instead of the old rounded
57% / 29% / 14%. These changes corrected calculations rather than measuring
new savings.

The vendor tables had no direct links to rate sources. Their stated date and
source were retained, without presenting the rates as current prices. The
43-rule measurement and related examples were identified as historical or
illustrative. The complete original remained available in the local backup.

## Language and writing

The two homepages retained matching sections, commands, functions and limits.
Each included a short reading table. The Chinese page identified the
English-only technical documents and linked the bilingual usage and rule files.

The prose followed the initial README's sequence: the problem, the chosen
behavior, an example or calculation, and the limitation relevant to that behavior.
The edit removed promotional openings, abstract labels and repeated general
disclaimers. Contribution, support, security, template guidance, issue forms and
the dated RC report were edited on the same basis. High-risk operation lists
and research figures were retained.

## Remaining work

The work did not import or reanalyze raw study data. Missing experiment settings
and rate sources remained unverified. Native Windows/macOS, remote CI and
live-model long-session results stayed at the status recorded in the RC report.

The existing release ZIP retained the files from its own build. The public-path
list would include the revised documents at the next build; the builder itself
was unchanged. The Chinese homepage labeled English-only technical documents,
rather than introducing a second translated account of the implementation.


## Checks performed

The local check read all 25 Markdown files, including the unchanged Skill files.
It verified 139 relative links and seven heading links, matching README
install/init/status/lifecycle commands, seven corresponding homepage sections and
their version and budget values. Code fences were balanced, and the Markdown
scan found no personal home-directory paths.

Hashes matched the saved copies for runtime code, Hooks, manifests, Skill
instructions, rule-template text and the existing release package. High-risk
operation lists also matched. The research report was unchanged through its
methods, results and limitations; only the final data-location section was
redacted and annotated. All 327 lines of the recovered README matched its saved
copy before the temporary root-level file was removed.

`systemd-run --user --scope -p MemoryMax=1G -p MemorySwapMax=0 python3 scripts/check_release.py`
exited 0. Python compilation, JSON, Bash, manifest versions, Hook structure,
bilingual template IDs, shared-launcher references and local links all passed.
The public-file list contained 53 files. The separate documentation check also
exited 0; its script and the pre-edit copies remain in the external local backup.

The unit suite and model/API tests were not rerun during this documentation
change. Their previous runs remained dated in the RC report.
