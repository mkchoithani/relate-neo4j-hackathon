"""Everything that talks to Relate lives here: loading the code graph and the
relationship questions people and agents ask of it.

Each public function takes an open `relate` connection and returns plain,
JSON-serialisable dicts, so the CLI, the MCP server and the HTML view all
share one implementation.
"""
from __future__ import annotations

import hashlib
import math
import os
import re

import relate

from .indexer import CodeGraph

DIM = 256  # size of the hashed "bag of identifier tokens" embedding


# --------------------------------------------------------------------------- #
# connection + loading
# --------------------------------------------------------------------------- #
def open_db(path: str, read_only: bool = False):
    return relate.connect(path, read_only=read_only)


def _tokens(text: str) -> list[str]:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)  # camelCase -> camel Case
    return [t for t in re.split(r"[^A-Za-z0-9]+", text.lower()) if len(t) > 1]


def embed(text: str) -> list[float]:
    """Tiny, dependency-free embedding: signed feature hashing of identifier
    tokens and their character trigrams. Good enough to land an agent near the
    right code; the graph does the rest. Swap in a real model for prose."""
    v = [0.0] * DIM
    for tok in _tokens(text):
        feats = [tok] + [tok[i:i + 3] for i in range(max(1, len(tok) - 2))]
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            v[h % DIM] += (1.0 if (h >> 32) & 1 else -1.0) * (2.0 if f == tok else 1.0)
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _batches(rows, n=500):
    for i in range(0, len(rows), n):
        yield rows[i:i + n]


def load(path: str, cg: CodeGraph, repo_root: str) -> dict:
    """(Re)build the graph file at `path` from an indexed CodeGraph."""
    if os.path.exists(path):
        os.remove(path)
    # Same id twice (property setters, `if/else` defs, overloads): keep the first.
    def _uniq(rows, key):
        seen = set()
        return [r for r in rows if not (key(r) in seen or seen.add(key(r)))]
    cg.modules = _uniq(cg.modules, lambda r: r["id"])
    cg.classes = _uniq(cg.classes, lambda r: r["id"])
    cg.functions = _uniq(cg.functions, lambda r: r["id"])
    cg.edges = {k: _uniq(v, lambda r: (r["src"], r["dst"])) for k, v in cg.edges.items()}
    db = open_db(path)
    for label in ("Module", "Class", "Function"):
        db.execute(f"CREATE INDEX {label.lower()}_id IF NOT EXISTS FOR (n:{label}) ON (n.id)")
    db.execute("CREATE FULLTEXT INDEX symbol_text IF NOT EXISTS "
               "FOR (n:Function|Class) ON EACH [n.name, n.doc]")

    # Store the repo root relative to the working directory when it is inside it, so a
    # committed graph file has no machine-specific paths and works from any clone.
    rel = os.path.relpath(os.path.abspath(repo_root))
    root = os.path.abspath(repo_root) if rel.startswith("..") else rel
    db.execute("CREATE (:Repo {root: $root, name: $name})",
               {"root": root, "name": os.path.basename(os.path.abspath(repo_root))})
    for rows in _batches(cg.modules):
        db.execute("UNWIND $rows AS r CREATE (m:Module) SET m = r", {"rows": rows})
    for rows in _batches(cg.classes):
        for r in rows:
            r["emb"] = embed(f"{r['name']} {r['doc']}")
        db.execute("UNWIND $rows AS r CREATE (c:Class) SET c = r, "
                   "c.emb = vector(r.emb, 256, FLOAT32)", {"rows": rows})
    for rows in _batches(cg.functions):
        for r in rows:
            r["emb"] = embed(f"{r['name']} {r['cls'] or ''} {r['doc']}")
            r["cls"] = r["cls"] or ""
        db.execute("UNWIND $rows AS r CREATE (f:Function) SET f = r, "
                   "f.emb = vector(r.emb, 256, FLOAT32)", {"rows": rows})
    db.execute("MATCH (f:Function) WHERE f.is_test SET f:Test")

    # Group edges by (source label, target label) so every MATCH hits an id index.
    label = {m["id"]: "Module" for m in cg.modules}
    label.update({c["id"]: "Class" for c in cg.classes})
    label.update({f["id"]: "Function" for f in cg.functions})
    groups: dict[tuple, list] = {}
    for rel, rows_all in cg.edges.items():
        for r in rows_all:
            groups.setdefault((rel, label[r["src"]], label[r["dst"]]), []).append(r)
    for (rel, a, b), rows_all in groups.items():
        props = " {how: r.how, line: r.line}" if rel == "CALLS" else ""
        for rows in _batches(rows_all):
            db.execute(f"UNWIND $rows AS r MATCH (s:{a} {{id: r.src}}), (d:{b} {{id: r.dst}}) "
                       f"CREATE (s)-[:{rel}{props}]->(d)", {"rows": rows})
    db.commit() if not db.autocommit else None
    stats = summary(db)
    db.close()
    return stats


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _rows(db, q, params=None):
    return [dict(r) for r in db.execute(q, params or {})]


def resolve(db, symbol: str) -> list[dict]:
    """Turn what a human types (`refund`, `Cart.total`, `shop.cart.Cart`) into node ids."""
    exact = _rows(db, "MATCH (n) WHERE (n:Function OR n:Class OR n:Module) AND n.id = $s "
                      "RETURN n.id AS id, labels(n) AS labels", {"s": symbol})
    if exact:
        return exact
    return _rows(db, "MATCH (n) WHERE (n:Function OR n:Class) AND "
                     "(n.id ENDS WITH $dot OR n.name = $s) "
                     "RETURN n.id AS id, labels(n) AS labels ORDER BY size(n.id) LIMIT 10",
                 {"s": symbol, "dot": "." + symbol})


def _plural(k: int, word: str) -> str:
    return f"{k} {word}{'' if k == 1 else 's'}"


def _need_one(db, symbol):
    hits = resolve(db, symbol)
    if not hits:
        raise LookupError(f"No symbol matches '{symbol}'. Try `find` to search by keyword.")
    if len(hits) > 1:
        ids = ", ".join(h["id"] for h in hits)
        raise LookupError(f"'{symbol}' is ambiguous: {ids}. Pass a fully qualified id.")
    return hits[0]


def _seed_ids(db, node_id: str) -> list[str]:
    """A class 'changes' when any of its methods change, so include them."""
    return [node_id] + [r["id"] for r in _rows(
        db, "MATCH (:Class {id: $id})-[:HAS_METHOD]->(m) RETURN m.id AS id", {"id": node_id})]


# --------------------------------------------------------------------------- #
# questions
# --------------------------------------------------------------------------- #
def repo_root(db) -> str:
    """Absolute repo root (relative roots resolve against the working directory)."""
    return os.path.abspath(_rows(db, "MATCH (r:Repo) RETURN r.root AS root")[0]["root"])


def summary(db) -> dict:
    counts = {r["label"]: r["n"] for r in _rows(
        db, "MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS n")}
    rels = {r["t"]: r["n"] for r in _rows(db, "MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS n")}
    return {"nodes": counts, "relationships": rels}


def find(db, text: str, k: int = 8) -> list[dict]:
    """Hybrid search: full-text on names/docstrings + vector similarity, merged."""
    out: dict[str, dict] = {}
    try:
        for r in _rows(db, "CALL db.index.fulltext.queryNodes('symbol_text', $q) "
                           "YIELD node, score RETURN node.id AS id, node.path AS path, "
                           "node.line AS line, node.doc AS doc, score LIMIT $k",
                       {"q": " OR ".join(_tokens(text)) or text, "k": k}):
            out[r["id"]] = {**r, "text_score": round(r.pop("score"), 3), "vec_score": 0.0}
    except relate.Error:
        pass
    for r in _rows(db, "MATCH (n) WHERE n:Function OR n:Class "
                       "WITH n, vector.similarity.cosine(n.emb, vector($v, 256, FLOAT32)) AS s "
                       "ORDER BY s DESC LIMIT $k "
                       "RETURN n.id AS id, n.path AS path, n.line AS line, n.doc AS doc, s",
                   {"v": embed(text), "k": k}):
        hit = out.setdefault(r["id"], {**{x: r[x] for x in ("id", "path", "line", "doc")},
                                       "text_score": 0.0})
        hit["vec_score"] = round(r["s"], 3)
    ranked = sorted(out.values(), key=lambda h: -(h["vec_score"] + min(h["text_score"], 1.0)))
    return ranked[:k]


def callers(db, symbol: str) -> dict:
    node = _need_one(db, symbol)
    rows = _rows(db, "MATCH (s) WHERE s.id IN $ids MATCH (c:Function)-[r:CALLS]->(s) "
                     "RETURN DISTINCT c.id AS id, c.path AS path, r.line AS line, r.how AS how, "
                     "s.id AS calls ORDER BY id", {"ids": _seed_ids(db, node["id"])})
    return {"symbol": node["id"], "callers": rows}


def callees(db, symbol: str) -> dict:
    node = _need_one(db, symbol)
    rows = _rows(db, "MATCH (s:Function {id: $id})-[r:CALLS]->(c) "
                     "RETURN c.id AS id, c.path AS path, r.line AS line, r.how AS how "
                     "ORDER BY r.line", {"id": node["id"]})
    return {"symbol": node["id"], "callees": rows}


def impact(db, symbol: str, depth: int = 6) -> dict:
    """Everything that can (transitively) reach this symbol through calls:
    the blast radius of changing it, grouped into code, modules and tests."""
    node = _need_one(db, symbol)
    depth = max(1, min(int(depth), 20))
    rows = _rows(db, f"MATCH (s) WHERE s.id IN $ids "
                     f"MATCH p = (c:Function)-[:CALLS*1..{depth}]->(s) "
                     f"WITH c, min(length(p)) AS dist "
                     f"RETURN c.id AS id, c.path AS path, c.line AS line, c.is_test AS is_test, "
                     f"c.module AS module, dist ORDER BY dist, id",
                 {"ids": _seed_ids(db, node["id"])})
    code = [r for r in rows if not r["is_test"]]
    tests = [r for r in rows if r["is_test"]]
    modules = sorted({r["module"] for r in code})
    return {"symbol": node["id"], "depth": depth,
            "affected_functions": code, "affected_modules": modules,
            "tests_to_run": tests,
            "summary": f"{_plural(len(code), 'function')} in {_plural(len(modules), 'module')} "
                       f"depend{'s' if len(code) == 1 else ''} on {node['id']}; "
                       f"{_plural(len(tests), 'test')} exercise{'s' if len(tests) == 1 else ''} it."}


def path_between(db, src: str, dst: str) -> dict:
    """How does `src` end up calling `dst`? Shortest call chain, if any."""
    a, b = _need_one(db, src), _need_one(db, dst)
    rows = _rows(db, "MATCH (a {id: $a}), (b {id: $b}) "
                     "MATCH p = shortestPath((a)-[:CALLS*..30]->(b)) "
                     "RETURN [n IN nodes(p) | n.id] AS chain, "
                     "[r IN relationships(p) | r.line] AS lines",
                 {"a": a["id"], "b": b["id"]})
    if not rows:
        return {"from": a["id"], "to": b["id"], "chain": None,
                "note": "No call path. Try reversing the arguments."}
    return {"from": a["id"], "to": b["id"], **rows[0], "hops": len(rows[0]["chain"]) - 1}


def tests_for_files(db, files: list[str], depth: int = 6) -> dict:
    """Given changed files (e.g. `git diff --name-only`), pick the tests to run."""
    files = [os.path.normpath(f) for f in files]
    changed = _rows(db, "MATCH (f) WHERE (f:Function OR f:Class) AND f.path IN $files "
                        "RETURN f.id AS id", {"files": files})
    ids = [r["id"] for r in changed]
    direct = _rows(db, "MATCH (t:Test) WHERE t.path IN $files RETURN t.id AS id, t.path AS path",
                   {"files": files})
    reached = _rows(db, f"MATCH (s) WHERE s.id IN $ids "
                        f"MATCH (t:Test)-[:CALLS*1..{int(depth)}]->(s) "
                        f"RETURN DISTINCT t.id AS id, t.path AS path", {"ids": ids})
    tests = {r["id"]: r for r in direct + reached}
    total = _rows(db, "MATCH (t:Test) RETURN count(t) AS n")[0]["n"]
    sel = sorted(tests.values(), key=lambda r: r["id"])
    return {"changed_files": files, "changed_symbols": len(ids), "tests": sel,
            "selected": len(sel), "total_tests": total,
            "pytest_args": sorted({f"{t['path']}::{t['id'].rsplit('.', 1)[1]}" for t in sel})}


def hotspots(db, k: int = 10) -> list[dict]:
    """Symbols the most code transitively depends on: change these carefully."""
    return _rows(db, "MATCH (s:Function) WHERE NOT s.is_test "
                     "OPTIONAL MATCH (c:Function)-[:CALLS*1..6]->(s) WHERE NOT c.is_test "
                     "WITH s, count(DISTINCT c) AS dependents "
                     "OPTIONAL MATCH (t:Test)-[:CALLS*1..6]->(s) "
                     "WITH s, dependents, count(DISTINCT t) AS tests "
                     "WHERE dependents > 0 "
                     "RETURN s.id AS id, s.path AS path, dependents, tests "
                     "ORDER BY dependents DESC, tests ASC LIMIT $k", {"k": k})


def untested(db, k: int = 20) -> list[dict]:
    """Code no test reaches, ranked by how much depends on it (riskiest first)."""
    return _rows(db, "MATCH (s:Function) WHERE NOT s.is_test AND NOT s.name STARTS WITH '_' "
                     "AND NOT EXISTS { MATCH (:Test)-[:CALLS*1..6]->(s) } "
                     "AND NOT EXISTS { MATCH (:Test)-[:CALLS*1..6]->(:Class)-[:HAS_METHOD]->(s) } "
                     "OPTIONAL MATCH (c:Function)-[:CALLS*1..6]->(s) "
                     "RETURN s.id AS id, s.path AS path, s.line AS line, "
                     "count(DISTINCT c) AS dependents ORDER BY dependents DESC, id LIMIT $k",
                 {"k": k})


def unused(db) -> list[dict]:
    """Functions nothing calls (candidates for deletion; entry points will show up too)."""
    return _rows(db, "MATCH (f:Function) WHERE NOT f.is_test AND NOT f.name STARTS WITH '__' "
                     "AND NOT EXISTS { MATCH ()-[:CALLS]->(f) } "
                     "RETURN f.id AS id, f.path AS path, f.line AS line ORDER BY id")


def import_cycles(db, k: int = 20) -> list[list[str]]:
    """Shortest distinct import cycles (A imports B ... imports A), shortest first."""
    rows = _rows(db, "MATCH (m:Module)-[:IMPORTS]->(n:Module) "
                     "MATCH p = shortestPath((n)-[:IMPORTS*..10]->(m)) "
                     "RETURN m.id AS start, [x IN nodes(p) | x.id] AS rest")
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: (len(r["rest"]), r["start"])):
        cycle = [r["start"]] + r["rest"]
        key = frozenset(cycle)
        if key not in seen:
            seen.add(key)
            out.append(cycle)
    return out[:k]


def context(db, symbol: str) -> dict:
    """One call that gives an agent what it needs before editing a symbol:
    its source, who calls it, what it calls, which tests cover it."""
    node = _need_one(db, symbol)
    props = _rows(db, "MATCH (n {id: $id}) RETURN n.id AS id, labels(n) AS labels, "
                      "n.path AS path, n.line AS line, n.end_line AS end_line, n.doc AS doc",
                  {"id": node["id"]})[0]
    root = repo_root(db)
    source = None
    if props["path"] and props["line"]:
        try:
            lines = open(os.path.join(root, props["path"]), encoding="utf-8").read().splitlines()
            end = props["end_line"] or props["line"] + 40
            source = "\n".join(lines[props["line"] - 1:end])
        except OSError:
            pass
    imp = impact(db, node["id"], depth=4)
    return {**props, "source": source,
            "callers": callers(db, node["id"])["callers"],
            "callees": callees(db, node["id"])["callees"] if "Function" in props["labels"] else [],
            "tests": imp["tests_to_run"], "impact_summary": imp["summary"]}


def read_cypher(db, statement: str, params: dict | None = None, limit: int = 100) -> dict:
    rows = []
    for i, r in enumerate(db.execute(statement, params or {})):
        if i >= limit:
            return {"rows": rows, "truncated": True, "note": f"Stopped at {limit} rows; add LIMIT."}
        rows.append({k: (v if not isinstance(v, relate.Vector) else f"<vector {v.dimension}>")
                     for k, v in dict(r).items()})
    return {"rows": rows, "truncated": False}


def export_view(db) -> dict:
    """Nodes + edges for the HTML view (no embeddings)."""
    nodes = _rows(db, "MATCH (n) WHERE n:Function OR n:Class "
                      "RETURN n.id AS id, n.name AS name, n.module AS module, n.path AS path, "
                      "n.line AS line, coalesce(n.is_test, false) AS is_test, "
                      "n:Class AS is_class, n.doc AS doc")
    edges = _rows(db, "MATCH (a)-[r:CALLS|HAS_METHOD|INHERITS]->(b) "
                      "RETURN a.id AS s, b.id AS t, type(r) AS type")
    return {"nodes": nodes, "edges": edges}
