# Blast Radius: Devpost submission

**Tagline:** See what breaks before you change it: a code graph in Relate for people, CI and AI coding agents.

---

## Inspiration

The most expensive question in software is small: *"If I change this function, what else
changes?"*

Today we answer it with grep. Grep finds the direct callers, but the real answer is transitive.
`checkout` calls `Cart.total`, which calls `tax_for`, which calls `apply_rate`, which calls
`round_cents`. A one-line change to a rounding helper changes what every customer pays, and none
of the files in that chain mention each other.

Coding agents make this worse and better at once. They edit faster than any human, but they build
their picture of a codebase by grepping and opening file after file. That burns context and still
misses the caller three hops away. Meanwhile CI runs the whole test suite on every pull request,
because nothing knows which tests a diff can actually affect.

All three problems are the same relationship question. That's what a graph is for, and Relate
makes it possible to put that graph *inside* the tool, with no database server to run.

## What it does

Blast Radius indexes a Python repository into a Relate graph of modules, classes, functions,
tests and the calls, imports and inheritance between them. It then answers relationship questions
through three front ends:

- **For people: a CLI and an interactive map.**
  - `blast impact round_cents`: 13 dependent functions across 6 modules, each with its distance in hops, plus the 5 tests that exercise it.
  - `blast path checkout round_cents`: the exact call chain, `checkout → Cart.total → round_cents`.
  - `blast risk`: the most depended-on code, code that no test reaches, unused functions and import cycles.
  - `blast viz`: a single HTML file. Click any node and its blast radius lights up, with a red warning when no test reaches it.
- **For AI agents: a read-only MCP server.** Seven tools (`find_symbols`, `symbol_context`, `impact`, `call_path`, `tests_for_change`, `risk_report`, `read_cypher`) give an agent the source, callers, callees and covering tests of a symbol in one call, instead of a dozen greps. Errors tell the agent how to fix its request: an ambiguous name returns the fully qualified options.
- **For CI: test selection.** `blast tests --git origin/main` maps a diff to the minimal set of tests that can reach the changed code and prints ready-to-run `pytest` arguments. A GitHub Actions workflow is included.

## How I built it

- **Indexer (pure Python, standard-library `ast`).** It parses every file and resolves calls in six ways: same-module, through imports and `__init__` re-exports, `self.`/`cls.` through base classes, simple local type inference (`c = Cart()`, `cart: Cart`), and two "unique name" fallbacks. Every `CALLS` relationship records *how* it was resolved, so low-confidence links can be audited with one Cypher query. Built-in method names like `append` are never guessed, so the graph under-reports rather than inventing links.
- **Relate as an embedded, single-file store.** Each codebase becomes one `.rl` file, written once with batched `UNWIND … CREATE` and indexes on every label's `id`. After that, the CLI, the MCP server and CI all open it `read_only=True`. Several read-only processes can share the file at the same time, so an agent and a human can query the same graph side by side and neither can corrupt it. The demo graph is committed to the repo at `data/shop.rl`; it's 256 KB and has no machine-specific paths.
- **The questions are Cypher.**
  - Impact is a reverse variable-length traversal, `(c:Function)-[:CALLS*1..6]->(s)`, with `min(length(p))` for the distance.
  - Call chains and import cycles use `shortestPath`.
  - "Untested" is an existential subquery: `NOT EXISTS { MATCH (:Test)-[:CALLS*1..6]->(s) }`.
  - `find` is a hybrid of a full-text index on names and docstrings and `vector.similarity.cosine` over a small, dependency-free hashed embedding. Search lands you near the right code, and the graph takes you the rest of the way.
- **The MCP server** is about 100 lines of JSON-RPC over stdio, with no SDK dependency.
- **The map** is a vanilla JavaScript force layout on a canvas, embedded with its data in one HTML file. No CDN, no server.

The only runtime dependency is `relate-db`.

## Challenges I ran into

- **Python is dynamic, and wrong edges are worse than missing ones.** My first indexer linked every `x.append(...)` to the one user-defined method called `append`. On pytest's own source, that made a tiny helper look like the most depended-on function in the codebase. I fixed it by never guessing built-in method or function names, limiting bare-name calls to top-level functions, and adding local type inference. On pytest's source, the top hotspots are now `Config.getini` and its helpers, which is believable.
- **Indexing speed.** My first load matched relationship targets without a label and took 8.8 seconds on pytest. Grouping relationships by source and target label, so every `MATCH` hits an index, brought it down to 0.7 seconds.
- **Too many import cycles.** Enumerating cycles with a variable-length pattern returned 1,271 rotations of the same cycles. Switching to `shortestPath` from each import back to its source, deduplicated by module set, gives the 20 shortest distinct cycles.
- **Making the graph file portable.** The first version stored the absolute repo path inside the graph. Storing it relative to where you ran `blast index` means the committed `.rl` file works in any clone.

## Accomplishments I'm proud of

- One tool call (`symbol_context`) replaces a whole grep-and-read loop for an agent.
- On real code (pytest's source: 2,200 symbols, 5,000+ relationships), indexing takes 0.7 seconds and queries come back in under 0.15 seconds, all in-process.
- The graph is honest: every link says how it was found, and the docs say plainly that impact is a lower bound.
- 12 end-to-end tests cover impact, typed resolution, shortest paths, test selection, the risk report, read-only enforcement and a full MCP round trip.

## What I learned

- Code is naturally a graph, and the questions developers care about most ("who depends on this?", "what reaches that?") are traversals, not lookups.
- An embedded graph changes the design. With no server and one file per graph, the graph becomes an artifact you can commit, cache in CI or hand to an agent, and throw away and rebuild in under a second.
- Read-only connections are an easy, strong guardrail for giving agents direct Cypher access.
- Vector search and graph traversal work well together: similarity finds the entry point, and relationships explain the context.

## What's next for Blast Radius

- More languages, through a tree-sitter front end that emits the same graph.
- Git history as `(:Commit)-[:TOUCHED]->(:Function)`, to find code that always changes together but never calls each other (hidden coupling).
- Coverage data as `(:Test)-[:EXECUTED]->(:Function)`, to check the static graph against what actually runs.
- A browser version using `@relate/relate-wasm`: drop in a `.rl` file and explore it with nothing to install.
- Real sentence embeddings with a Relate vector index for natural-language code search.

## Built with

`relate` (Relate by Neo4j: embedded graph database, Cypher, vector similarity, full-text index) ·
`python` · `ast` · `model-context-protocol` · `javascript` · `html5-canvas` · `github-actions` ·
`pytest`

## Try it

- **Code:** https://github.com/mkchoithani/relate-neo4j-hackathon
- **First result in one command after `pip install -e .`:** `blast --db data/shop.rl impact round_cents`
