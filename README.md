# Blast Radius

**See what breaks before you change it.**

Blast Radius turns a Python codebase into a graph of modules, classes, functions, tests and the
calls between them. It stores that graph in [Relate](https://relatedb.ai), the embedded graph
database. People, CI pipelines and AI coding agents can then ask the questions that grep can't
answer:

- *If I change `round_cents`, what else changes?* 13 functions in 6 modules, 2 hops away at most.
- *Which tests do I actually need to run for this diff?* 2 of 5, ready-made `pytest` arguments.
- *How does `checkout` end up calling `round_cents`?* `checkout → Cart.total → round_cents`.
- *What is heavily depended on but never tested?* Ranked by how much code sits on top of it.

```text
$ blast impact round_cents
13 functions in 6 modules depend on shop.money.round_cents; 5 tests exercise it.

Affected code (13)
  • shop.cart.Cart.subtotal       (1 hop, shop/cart.py:28)
  • shop.money.apply_rate         (1 hop, shop/money.py:9)
  • shop.checkout.checkout        (2 hops, shop/checkout.py:7)
  • shop.reports.tax_summary      (2 hops, shop/reports.py:6)
  …
Tests to run (5)
  • tests.test_cart.test_total_with_coupon
  …
```

It runs entirely in-process: `pip install`, index, query. No server, no signup. The whole graph
lives in one `.rl` file you can delete, commit or hand to an agent.

## Why a graph?

The answer to "what does this change affect?" is a **relationship question**, and it is
transitive: `checkout` calls `Cart.total`, `Cart.total` calls `tax_for`, `tax_for` calls
`apply_rate`, and `apply_rate` calls `round_cents`. Text search finds the one direct caller.
The graph finds all of them in one variable-length traversal:

```cypher
MATCH p = (caller:Function)-[:CALLS*1..6]->(:Function {id: 'shop.money.round_cents'})
RETURN caller.id, min(length(p)) AS hops
```

This is also where coding agents waste most of their context. They `grep`, open five files, grep
again, and still miss the caller three hops away. With Blast Radius one tool call returns the
source, the callers, the callees and the tests that cover a symbol.

## Quickstart

```bash
git clone https://github.com/mkchoithani/relate-neo4j-hackathon && cd relate-neo4j-hackathon
python -m venv .venv && source .venv/bin/activate
pip install -e .            # pulls in relate-db, the only dependency
```

```bash
blast index examples/shop   # writes .blast/graph.rl (well under a second)
```

```bash
blast impact round_cents
```

Then try the rest:

```bash
blast find "refund money back"          # hybrid full-text + vector search
blast context Cart.discount             # source + callers + callees + tests, for agents
blast path checkout round_cents         # shortest call chain
blast tests shop/tax.py                 # tests to run for changed files
blast tests --git main                  # ...or for everything changed since main
blast risk                              # hotspots, untested code, dead code, import cycles
blast query "MATCH (t:Test)-[:CALLS*]->(f {name:'charge_card'}) RETURN t.id"
blast viz && open blast-radius.html     # interactive map, click a node to see its radius
```

Every command takes `--json` for machine-readable output and `--db PATH` to pick a graph file.

## Three ways to use it

### 1. People: the interactive map

`blast viz` writes one self-contained HTML file (no CDN, no server). Click a node, or search
for one, and its blast radius lights up. The sidebar lists the dependents, the modules and
the tests. If no test reaches the code, it warns you in red.
`examples/shop-blast-radius.html` is a pre-built copy.

### 2. Agents: an MCP server

```bash
claude mcp add blast-radius -- blast --db .blast/graph.rl mcp
```

You can also use the included [`.mcp.json`](.mcp.json). The server opens the graph
**read-only**, so an agent can explore but never corrupt it. It exposes:

| Tool | What it answers |
| --- | --- |
| `find_symbols` | "Where is the code that handles refunds?" (hybrid search) |
| `symbol_context` | Source, callers, callees, covering tests and a one-line impact summary |
| `impact` | Transitive dependents, grouped into code, modules and tests |
| `call_path` | Shortest call chain A → B |
| `tests_for_change` | Minimal test set and `pytest` args for a list of changed files |
| `risk_report` | Hotspots, untested-but-depended-on code, unused functions, import cycles |
| `read_cypher` | Free-form read-only Cypher for anything else (schema in the description) |

Errors go back to the agent as tool results it can act on. If two classes both define `save`,
asking for `save` returns `'save' is ambiguous: app.User.save, app.Order.save. Pass a fully
qualified id.`, and an unknown name suggests using `find_symbols`.
[`AGENTS.md`](AGENTS.md) is a drop-in note that tells coding agents when to use each tool.

### 3. CI: run only the affected tests

```bash
pytest $(blast --json tests --git origin/main | jq -r '.pytest_args | join(" ")')
```

[`examples/ci/blast-radius.yml`](examples/ci/blast-radius.yml) is a GitHub Actions workflow.
It indexes the repo, picks the tests for the PR's diff and falls back to the full suite when
nothing matches.

## How it works

```
 your repo ──ast──▶ indexer.py ──UNWIND batches──▶ Relate (.rl file) ◀── graph.py queries
                                                         ▲                  ▲   ▲   ▲
                                                         │                cli  mcp  viz
                                                read_only=True for queries
```

| File | Role |
| --- | --- |
| [`blastradius/indexer.py`](blastradius/indexer.py) | Parses source with stdlib `ast` and resolves calls (pure Python, no DB) |
| [`blastradius/graph.py`](blastradius/graph.py) | All Relate code: schema, bulk load, every query. Returns plain dicts |
| [`blastradius/cli.py`](blastradius/cli.py) | The `blast` command |
| [`blastradius/mcp_server.py`](blastradius/mcp_server.py) | Dependency-free MCP (JSON-RPC over stdio) server |
| [`blastradius/viz.py`](blastradius/viz.py) | Single-file HTML force-directed map (vanilla JS, canvas) |

### The graph model

```
(:Module)-[:IMPORTS]->(:Module)
(:Module)-[:DEFINES]->(:Class | :Function)
(:Class)-[:HAS_METHOD]->(:Function)
(:Class)-[:INHERITS]->(:Class)
(:Function)-[:CALLS {how, line}]->(:Function | :Class)
(:Function:Test)          test functions carry an extra label
```

Node keys: `id` (fully qualified, e.g. `shop.cart.Cart.total`), `name`, `module`, `path`,
`line`, `end_line`, `loc`, `doc` (first docstring line), `is_test`, and `emb`, a 256-d
`FLOAT32` vector.

### Relate features this uses

- **Embedded, file-backed store**: `relate.connect(".blast/graph.rl")`, one file per graph.
- **Read-only connections** (`read_only=True`) for the CLI and MCP server, so agents can't write.
- **Batched writes** with `UNWIND $rows … CREATE` and indexes on `id` for every label.
  Indexing pytest's own source (2,200 symbols, 5,000+ relationships) takes about 0.7s.
- **Variable-length traversal** (`[:CALLS*1..6]`) for impact, test selection and hotspots.
- **`shortestPath`** for call chains and for finding the shortest distinct import cycles.
- **Existential subqueries** (`NOT EXISTS { MATCH (:Test)-[:CALLS*1..6]->(s) }`) for untested code.
- **Full-text index** over names and docstrings, plus **vector similarity**
  (`vector.similarity.cosine`) on a small hashed embedding. `find` merges the two scores.
  Search lands you near the right code, and the graph takes you the rest of the way.
- **Multi-label nodes** (`:Function:Test`) and relationship properties (`CALLS.how`, `CALLS.line`).

### Call resolution and its honesty

Python is dynamic, so the indexer records *how* it resolved each call in `CALLS.how`:

| `how` | Meaning | Confidence |
| --- | --- | --- |
| `local` | Function or class defined in the same module | high |
| `import` | Followed an `import` / `from … import`, including re-exports in `__init__` | high |
| `self` | `self.m()` / `cls.m()` in a class or its bases | high |
| `typed` | `x.m()` where `x = Cls(...)`, `x: Cls` or a parameter annotated `Cls` | high |
| `attr-unique` | `obj.m()` where exactly one user-defined method is named `m` (built-in names like `append` are never guessed) | medium |
| `name-unique` | Bare `f()` matching exactly one top-level function in the repo (never a builtin) | medium |

Calls it cannot resolve (dynamic dispatch, `getattr`, callbacks, decorators that swap
functions) are left out rather than guessed. **The graph under-reports rather than invents
links.** Treat `impact` as a strong lower bound, not proof that nothing else breaks. You can
audit the low-confidence links:

```cypher
MATCH (f)-[r:CALLS]->(g) WHERE r.how IN ['attr-unique','name-unique']
RETURN f.id, g.id, r.line
```

## More queries

[`docs/cypher-cookbook.md`](docs/cypher-cookbook.md) has ready-to-run Cypher for module
coupling, call chains from tests, who-imports-what and more.

## Tests

```bash
pip install pytest && pytest
```

The suite indexes `examples/shop` into a temporary Relate file. It checks impact, typed call
resolution, shortest paths, test selection, the risk report, read-only enforcement and a full
MCP round trip.

## Ideas for extending it

- **Other languages**: the database layer doesn't care where nodes come from. Add a tree-sitter
  front end that emits the same `CodeGraph`.
- **Real embeddings**: swap `graph.embed()` for a sentence model and create a `VECTOR INDEX`.
- **History**: load `git log` as `(:Commit)-[:TOUCHED]->(:Function)` to find functions that
  change together but don't call each other (hidden coupling).
- **Browser**: export the `.rl` file and query it client-side with `@relate/relate-wasm`.
- **Coverage**: import `coverage.py` data as `(:Test)-[:EXECUTED]->(:Function)` edges to check
  the static graph against what actually runs.

## License

Apache-2.0
