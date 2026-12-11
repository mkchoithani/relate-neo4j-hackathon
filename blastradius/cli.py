"""`blast` command line. Every command prints readable text, or JSON with --json
(the shape agents and CI want)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

from . import graph, indexer, mcp_server, viz

DEFAULT_DB = os.path.join(".blast", "graph.rl")


def _print(data, as_json, fmt):
    if as_json:
        print(json.dumps(data, indent=2, default=str))
    else:
        fmt(data)


def _n(k, word):
    return f"{k} {word}{'' if k == 1 else 's'}"


def _list(title, rows, key="id", extra=None):
    print(f"\n{title} ({len(rows)})")
    for r in rows:
        tail = f"  ({extra(r)})" if extra else ""
        print(f"  • {r[key]}{tail}")


def cmd_index(a):
    t0 = time.time()
    cg = indexer.index_repo(a.repo)
    os.makedirs(os.path.dirname(os.path.abspath(a.db)), exist_ok=True)
    stats = graph.load(a.db, cg, a.repo)
    stats["seconds"] = round(time.time() - t0, 2)
    stats["db"] = a.db
    _print(stats, a.json, lambda s: print(
        f"Indexed {a.repo} into {a.db} in {s['seconds']}s\n"
        f"  nodes: {', '.join(f'{k} {v}' for k, v in sorted(s['nodes'].items()))}\n"
        f"  relationships: {', '.join(f'{k} {v}' for k, v in sorted(s['relationships'].items()))}"))


def cmd_find(a, db):
    _print(graph.find(db, a.text), a.json, lambda rows: [
        print(f"{r['vec_score'] + min(r['text_score'], 1):.2f}  {r['id']}  "
              f"{r['path']}:{r['line']}  {r['doc'] or ''}") for r in rows])


def cmd_impact(a, db):
    def fmt(d):
        print(d["summary"])
        _list("Affected code", d["affected_functions"],
              extra=lambda r: f"{r['dist']} hop{'s' * (r['dist'] > 1)}, {r['path']}:{r['line']}")
        _list("Tests to run", d["tests_to_run"], extra=lambda r: r["path"])
        if not d["tests_to_run"]:
            print("  ⚠ No test reaches this symbol.")
    _print(graph.impact(db, a.symbol, a.depth), a.json, fmt)


def cmd_callers(a, db):
    _print(graph.callers(db, a.symbol), a.json, lambda d: _list(
        f"Callers of {d['symbol']}", d["callers"], extra=lambda r: f"{r['path']}:{r['line']}, {r['how']}"))


def cmd_callees(a, db):
    _print(graph.callees(db, a.symbol), a.json, lambda d: _list(
        f"{d['symbol']} calls", d["callees"], extra=lambda r: f"line {r['line']}, {r['how']}"))


def cmd_path(a, db):
    def fmt(d):
        if not d["chain"]:
            print(f"{d['from']} never reaches {d['to']}. {d['note']}")
            return
        print(f"{d['from']} reaches {d['to']} in {d['hops']} hops:")
        for i, n in enumerate(d["chain"]):
            line = f"   (line {d['lines'][i - 1]})" if i else ""
            print(f"  {'  ' * i}{'└─ ' if i else ''}{n}{line}")
    _print(graph.path_between(db, a.source, a.target), a.json, fmt)


def cmd_tests(a, db):
    files = a.files
    if a.git:
        out = subprocess.run(["git", "-C", graph.repo_root(db), "diff", "--name-only", a.git],
                             capture_output=True, text=True, check=True).stdout
        files = [f for f in out.split() if f.endswith(".py")]

    def fmt(d):
        n, f = d["changed_symbols"], len(d["changed_files"])
        print(f"{d['selected']} of {d['total_tests']} tests cover {n} symbol{'s' * (n != 1)} "
              f"in {f} changed file{'s' * (f != 1)}")
        if d["pytest_args"]:
            print("\npytest " + " ".join(d["pytest_args"]))
    _print(graph.tests_for_files(db, files), a.json, fmt)


def cmd_risk(a, db):
    data = {"hotspots": graph.hotspots(db), "untested": graph.untested(db),
            "unused": graph.unused(db), "import_cycles": graph.import_cycles(db)}

    def fmt(d):
        _list("Hotspots: most depended-on code", d["hotspots"],
              extra=lambda r: f"{_n(r['dependents'], 'dependent')}, {_n(r['tests'], 'test')}")
        _list("Untested, ranked by dependents", d["untested"],
              extra=lambda r: f"{_n(r['dependents'], 'dependent')}, {r['path']}:{r['line']}")
        _list("Never called (dead code or entry points)", d["unused"],
              extra=lambda r: f"{r['path']}:{r['line']}")
        print(f"\nImport cycles ({len(d['import_cycles'])})")
        for c in d["import_cycles"]:
            print("  • " + " → ".join(c))
    _print(data, a.json, fmt)


def cmd_context(a, db):
    def fmt(d):
        print(f"{d['id']}  {d['path']}:{d['line']}\n{d['impact_summary']}\n")
        if d["source"]:
            print(d["source"])
        _list("Called by", d["callers"], extra=lambda r: f"{r['path']}:{r['line']}")
        _list("Calls", d["callees"])
        _list("Covered by tests", d["tests"])
    _print(graph.context(db, a.symbol), a.json, fmt)


def cmd_query(a, db):
    params = json.loads(a.params) if a.params else {}
    res = graph.read_cypher(db, a.cypher, params, limit=a.limit)
    _print(res, a.json, lambda d: ([print(json.dumps(r, default=str)) for r in d["rows"]],
                                    d["truncated"] and print(d["note"])))


def cmd_viz(a, db):
    name = graph._rows(db, "MATCH (r:Repo) RETURN r.name AS name")[0]["name"]
    html = viz.render(graph.export_view(db), name)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Wrote {a.out}; open it in a browser.")


def main(argv=None):
    p = argparse.ArgumentParser(prog="blast", description="See what breaks before you change it. "
                                "A Python code graph stored in Relate.")
    p.add_argument("--db", default=DEFAULT_DB, help=f"graph file (default {DEFAULT_DB})")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("index", help="parse a repo into the graph");    s.add_argument("repo", nargs="?", default=".")
    s = sub.add_parser("find", help="hybrid keyword + vector search");  s.add_argument("text")
    s = sub.add_parser("impact", help="blast radius of changing a symbol"); s.add_argument("symbol")
    s.add_argument("--depth", type=int, default=6)
    s = sub.add_parser("callers", help="direct callers");              s.add_argument("symbol")
    s = sub.add_parser("callees", help="direct callees");              s.add_argument("symbol")
    s = sub.add_parser("path", help="shortest call chain A → B");     s.add_argument("source"); s.add_argument("target")
    s = sub.add_parser("tests", help="tests to run for changed files")
    s.add_argument("files", nargs="*"); s.add_argument("--git", metavar="REV", help="use `git diff --name-only REV`")
    sub.add_parser("risk", help="hotspots, untested code, dead code, import cycles")
    s = sub.add_parser("context", help="everything an agent needs before editing a symbol"); s.add_argument("symbol")
    s = sub.add_parser("query", help="read-only Cypher"); s.add_argument("cypher")
    s.add_argument("--params", help="JSON object"); s.add_argument("--limit", type=int, default=100)
    s = sub.add_parser("viz", help="write an interactive HTML map"); s.add_argument("--out", default="blast-radius.html")
    sub.add_parser("mcp", help="serve the graph to agents over MCP (stdio)")

    a = p.parse_args(argv)
    if a.cmd == "index":
        return cmd_index(a)
    if not os.path.exists(a.db):
        sys.exit(f"No graph at {a.db}. Run `blast index <repo>` first.")
    if a.cmd == "mcp":
        return mcp_server.serve(a.db)
    db = graph.open_db(a.db, read_only=True)
    try:
        globals()[f"cmd_{a.cmd}"](a, db)
    except LookupError as e:
        sys.exit(str(e).strip("'\""))
    finally:
        db.close()


if __name__ == "__main__":
    main()
