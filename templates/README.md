# Rule templates

Templates provide rule examples that can be modified. The user chooses at the first initialization, or starts from an empty rule set. The plugin does not load a template automatically, and templates are not divided by model.

| Pack | File | IDs |
| --- | --- | --- |
| Starter, 9 rules | [starter](en/starter.txt) | R001–R009 |
| Coding, 5 rules | [coding](en/coding.txt) | R101–R105 |
| Writing, 7 rules | [writing](en/writing.txt) | R201–R207 |

Starter covers task completion, insufficient material, evidence, scope, existing authorization, output requirements, answer style, challenging incorrect premises and blocked work. The other two packs add preferences for code and for writing. The three packs contain 21 rules in total. The same ID has the same meaning in the Chinese and English versions. When rules are added to an existing set, they are compared with the existing entries first; a requirement that is already covered can be merged rather than added again.

## Possible side effects

R002/R005 may cause unnecessary questions; R004 may restrict the scope too much; R003/R103 may add too much verification detail; R007 may turn into a formulaic status report; R203 may produce a list where prose is more suitable; R002 may reduce necessary confirmation; R009 may increase questioning of the user's premises; R008/R205 may reduce necessary clarification and qualification, so keep the specific basis when a misunderstanding is common or consequential. A rule with these effects can be changed or deleted. R005 already exempts operations within the scope of an existing authorization, and R006 preserves the format requested by the user.

## Using a rule pack

`init --template starter --lang en` or `zh` explicitly selects Starter. `init --empty` creates empty rules. Template initialization does not overwrite an existing rule file. An existing rule set can first be previewed with `preview import --file /absolute/path/to/templates/en/coding.txt`, and imported with `import --file ...` after confirmation.

An import assigns new local IDs. The template IDs identify the correspondence between the Chinese and the English version and need not reuse an existing local ID. When switching language, compare the meanings first; both language versions should not be imported.

[中文](README.zh.md)
