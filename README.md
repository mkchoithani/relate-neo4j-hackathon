# Blast Radius

See what breaks before you change it: a code graph in Relate that shows people, CI and AI coding agents every caller, module and test a change affects.

## Use case

Before you change a function, you need to know what depends on it. Text search only finds the
direct callers. The real answer is **transitive**. In the demo shop app, `checkout` calls
`Cart.total`, which calls `tax_for`, which calls `apply_rate`, which calls `round_cents`.
`Cart.total` also calls `round_cents` directly. Either way, a change to `round_cents`
changes what a customer pays at checkout, even though `checkout` never mentions it.

People miss these chains during code review. CI runs the whole test suite because it can't tell
which tests matter. AI coding agents spend much of their context grepping and opening files, and
still miss the caller three hops away.

Blast Radius indexes a Python repo into a graph and answers these relationship questions
directly:

| Question | Command | Demo answer |
| --- | --- | --- |
| What breaks if I change this? | `blast impact round_cents` | 13 functions in 6 modules, 5 tests |
| Which tests should I run for this diff? | `blast tests shop/tax.py` | 2 of 5, with `pytest` arguments |
| How does A end up calling B? | `blast path checkout round_cents` | `checkout → Cart.total → round_cents` |
| What's risky? | `blast risk` | `round_cents` has the most dependents; no test reaches `refund_card` |
| Everything before I edit this | `blast context Cart.discount` | source, callers, callees, tests |

**The relationships that matter:**

| Relationship | Why it matters |
| --- | --- |
| `(:Function)-[:CALLS]->(:Function)` | Followed in reverse and transitively, this gives the blast radius |
| `(:Test)-[:CALLS*]->(:Function)` | Which tests actually exercise a piece of code, so CI can run just those |
| `(:Class)-[:HAS_METHOD]->(:Function)` | Changing a class means changing its methods, so impact includes their callers |
| `(:Class)-[:INHERITS]->(:Class)` | `self.save()` may live in a parent class |
| `(:Module)-[:IMPORTS]->(:Module)` | Coupling between modules and import cycles |

It has three front ends on one graph:
- a **CLI** for people and CI
- a **read-only MCP server** for coding agents
- a **self-contained HTML map**: click a node and its blast radius lights up

## How it uses Relate

- **Mode:** single file (`.rl`). The indexer writes one file per codebase, `.blast/graph.rl` by default. The demo graph committed to this repo is [`data/shop.rl`](data/shop.rl). The test suite builds graphs in temporary files.

- **Why this mode:**
  - **The graph is an artifact you can hand over.** You can commit it, attach it to a CI run, copy it to another machine or give it to an agent. It's one 256 KB file for the demo, with no server and no folder of segments. When the code changes, delete it and re-index; that takes under a second (about 0.7s for pytest's own source, 2,200 symbols).
  - **It fits the access pattern.** One process writes the graph once, at index time. After that, everything only reads. The CLI and the MCP server open the file with `read_only=True`, and several read-only processes can open the same `.rl` file at the same time. (I checked: a second reader works, and a writer gets `storage locked` while a reader is open.) So an agent's MCP server and your terminal can query the same graph side by side, and nothing can change it by accident.
  - **Why not in-memory?** The graph would vanish when the process exits. The CLI is a new process on every command, so every query would mean re-indexing, and an MCP server couldn't share a graph with the terminal.
  - **Why not directory mode?** It's built for a graph that's continuously written to, with live readers. A code index is rebuilt rather than edited, and one file is easier to ship.

- **What the graph models:** the structure of a codebase and who depends on whom.

  ```
  (:Module)-[:IMPORTS]->(:Module)
  (:Module)-[:DEFINES]->(:Class | :Function)
  (:Class)-[:HAS_METHOD]->(:Function)
  (:Class)-[:INHERITS]->(:Class)
  (:Function)-[:CALLS {how, line}]->(:Function | :Class)
  (:Function:Test)                      test functions carry an extra label
  (:Repo {root, name})                  where the source lives, so `context` can show code
  ```

  - Node properties: `id` (fully qualified, e.g. `shop.cart.Cart.total`), `name`, `module`, `path`, `line`, `end_line`, `loc`, `doc` (first docstring line), `is_test`, and `emb`, a 256-dimension `FLOAT32` vector.
  - `CALLS.how` records how each call was resolved, so every link can be audited (see [Call resolution](#call-resolution-and-its-limits)).

- **Relate features used:**

  | Feature | Where |
  | --- | --- |
  | Embedded single-file store, `read_only=True` connections | [`graph.py`](blastradius/graph.py): `open_db`, `load` |
  | Range indexes on `id` for every label, batched `UNWIND $rows … CREATE` | bulk load |
  | Variable-length traversal `[:CALLS*1..6]`, `min(length(p))` for distance | `impact`, `tests_for_files`, `hotspots` |
  | `shortestPath` | `path_between`, shortest distinct `import_cycles` |
  | Existential subqueries `NOT EXISTS { MATCH (:Test)-[:CALLS*1..6]->(s) }` | `untested` |
  | Full-text index on names and docstrings | `find` |
  | Vector values plus `vector.similarity.cosine` | `find` (hybrid with full-text) |
  | Multiple labels (`:Function:Test`), relationship properties | schema |
  | Read-only Cypher exposed to agents, with clear error messages | MCP `read_cypher` |

## Setup and run

**Prerequisites:** Python 3.9 or newer and git. Relate comes from pip (`relate-db`, the only
dependency). There's no server to run and no account to create.

```bash
git clone https://github.com/mkchoithani/relate-neo4j-hackathon && cd relate-neo4j-hackathon
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

**First result in one command**, using the committed demo graph (run these from the repo root):

```bash
blast --db data/shop.rl impact round_cents
```

```text
13 functions in 6 modules depend on shop.money.round_cents; 5 tests exercise it.

Affected code (13)
  • shop.cart.Cart.subtotal       (1 hop, shop/cart.py:28)
  • shop.checkout.checkout        (2 hops, shop/checkout.py:7)
  • shop.reports.tax_summary      (2 hops, shop/reports.py:6)
  …
Tests to run (5)
  • tests.test_cart.test_total_with_coupon
  …
```

**Index a codebase yourself** (the demo app, or any Python repo):

```bash
blast index examples/shop                # writes .blast/graph.rl
blast impact round_cents                 # blast radius of a change
blast find "refund money back"           # hybrid full-text + vector search
blast context Cart.discount              # source, callers, callees, tests
blast path checkout round_cents          # shortest call chain
blast tests shop/tax.py                  # tests to run for changed files
blast tests --git main                   # ...or for everything changed since main
blast risk                               # hotspots, untested code, dead code, import cycles
blast query "MATCH (t:Test)-[:CALLS*]->(f {name:'charge_card'}) RETURN t.id"
blast viz && open blast-radius.html      # interactive map
```

Every command takes `--json` for machine-readable output and `--db PATH` to pick a graph file.
A pre-built map is at [`examples/shop-blast-radius.html`](examples/shop-blast-radius.html).

**Connect a coding agent (MCP):**

```bash
claude mcp add blast-radius -- blast --db .blast/graph.rl mcp
```

Any MCP client works; the included [`.mcp.json`](.mcp.json) is a ready-made config. Tools:

| Tool | What it answers |
| --- | --- |
| `find_symbols` | Where is the code that handles X? |
| `symbol_context` | Source, callers, callees, covering tests and an impact summary |
| `impact` | Transitive dependents, grouped into code, modules and tests |
| `call_path` | Shortest call chain A → B |
| `tests_for_change` | Minimal test set and `pytest` args for changed files |
| `risk_report` | Hotspots, untested code, unused functions, import cycles |
| `read_cypher` | Any read-only Cypher query (the schema is in the tool description) |

[`AGENTS.md`](AGENTS.md) tells coding agents when to use each tool.

**Run only the affected tests in CI:**

```bash
pytest $(blast --json tests --git origin/main | jq -r '.pytest_args | join(" ")')
```

A GitHub Actions workflow is in [`examples/ci/blast-radius.yml`](examples/ci/blast-radius.yml).

**Run the project's own tests:**

```bash
pip install pytest && pytest
```

There are 12 end-to-end tests: impact, typed call resolution, shortest paths, test selection, the
risk report, error messages, read-only enforcement and a full MCP round trip.

## Where the data lives

| Path | What it is |
| --- | --- |
| [`data/shop.rl`](data/shop.rl) | **The persistent Relate store committed to this repo.** A single-file graph of [`examples/shop`](examples/shop), ready to query with `--db data/shop.rl`. |
| `.blast/graph.rl` | The default location for graphs you build with `blast index` (git-ignored, rebuilt in under a second). |
| [`examples/shop/`](examples/shop) | The source code the demo graph was built from. |

The store records its source root relative to where you ran `blast index` (here
`examples/shop`), so the committed file has no machine-specific paths. To rebuild it:

```bash
blast --db data/shop.rl index examples/shop
```

Run that from the repo root. To open the store from your own Python code:

```python
import relate
db = relate.connect("data/shop.rl", read_only=True)
for row in db.execute("MATCH (t:Test)-[:CALLS*1..6]->(f {name: 'tax_for'}) RETURN DISTINCT t.id AS test"):
    print(row["test"])
```

---

## How it works

```
 your repo ──ast──▶ indexer.py ──UNWIND batches──▶ data/*.rl (Relate) ◀── graph.py queries
                                                                            ▲    ▲    ▲
                                                                           cli  mcp  viz
```

| File | Role |
| --- | --- |
| [`blastradius/indexer.py`](blastradius/indexer.py) | Parses source with the standard-library `ast` module and resolves calls (pure Python, no database) |
| [`blastradius/graph.py`](blastradius/graph.py) | All Relate code: schema, bulk load, every query. Returns plain dicts |
| [`blastradius/cli.py`](blastradius/cli.py) | The `blast` command |
| [`blastradius/mcp_server.py`](blastradius/mcp_server.py) | MCP server over stdio with no extra dependencies |
| [`blastradius/viz.py`](blastradius/viz.py) | Single-file HTML force-directed map (vanilla JS, canvas) |

### Call resolution and its limits

Python is dynamic, so the indexer records *how* it resolved each call in `CALLS.how`:

| `how` | Meaning | Confidence |
| --- | --- | --- |
| `local` | Function or class defined in the same module | high |
| `import` | Followed an `import` or `from … import`, including re-exports in `__init__` | high |
| `self` | `self.m()` or `cls.m()` in a class or its base classes | high |
| `typed` | `x.m()` where `x = Cls(...)`, `x: Cls` or a parameter annotated `Cls` | high |
| `attr-unique` | `obj.m()` where exactly one user-defined method is named `m` (built-in names like `append` are never guessed) | medium |
| `name-unique` | A bare `f()` matching exactly one top-level function in the repo (never a builtin) | medium |

Calls it can't resolve (dynamic dispatch, `getattr`, callbacks, decorators that swap functions)
are left out rather than guessed. The graph under-reports rather than inventing links, so treat
`impact` as a strong lower bound, not proof that nothing else breaks. To audit the medium-confidence links:

```cypher
MATCH (f)-[r:CALLS]->(g) WHERE r.how IN ['attr-unique','name-unique'] RETURN f.id, g.id, r.line
```

More ready-to-run queries are in [`docs/cypher-cookbook.md`](docs/cypher-cookbook.md).

## What's next

- **Other languages:** add a tree-sitter front end that emits the same graph. The Relate layer doesn't change.
- **Real embeddings:** replace the hashed embedding with a sentence model, and add a vector index.
- **History:** load `git log` as `(:Commit)-[:TOUCHED]->(:Function)` to find code that changes together without calling each other.
- **Browser:** query the `.rl` file client-side with `@relate/relate-wasm`.
- **Coverage:** import `coverage.py` data as `(:Test)-[:EXECUTED]->(:Function)` to check the static graph against what actually runs.

## License

Apache-2.0
