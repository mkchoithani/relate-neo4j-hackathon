# Using Blast Radius from a coding agent

This repo has a code graph at `.blast/graph.rl` (build it with `blast index .`).
Before you change a function or class, ask the graph instead of grepping:

| You want to know | Run (CLI) | or MCP tool |
| --- | --- | --- |
| Where is the code for X? | `blast find "X"` | `find_symbols` |
| What will I break? | `blast impact <symbol>` | `impact` |
| Everything before editing | `blast context <symbol>` | `symbol_context` |
| How does A reach B? | `blast path A B` | `call_path` |
| Which tests to run after my edit | `blast tests --git HEAD` | `tests_for_change` |
| Risky or dead code | `blast risk` | `risk_report` |
| Anything else | `blast query "<cypher>"` | `read_cypher` |

Add `--json` to any CLI command for machine-readable output. Errors say how
to fix themselves (e.g. an ambiguous name lists the fully qualified options).
After editing, re-run `blast index .` (it takes under a second for most repos).
