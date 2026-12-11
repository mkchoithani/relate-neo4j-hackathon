"""A minimal MCP server (stdio, JSON-RPC 2.0) exposing the code graph to agents.

No MCP SDK needed: the protocol subset used here is initialize, tools/list and
tools/call. The graph is opened read-only, so agents can explore but not
change it. Register it with e.g.

    claude mcp add blast-radius -- python -m blastradius --db .blast/graph.rl mcp
"""
from __future__ import annotations

import json
import sys

from . import graph

TOOLS = {
    "find_symbols": ("Search functions and classes by keyword or description "
                     "(hybrid full-text + vector). Start here when you don't know the exact name.",
                     {"query": {"type": "string"}, "k": {"type": "integer", "default": 8}},
                     ["query"], lambda db, a: graph.find(db, a["query"], a.get("k", 8))),
    "symbol_context": ("Before editing a symbol: its source, direct callers, callees, the tests "
                       "that cover it, and a one-line blast-radius summary.",
                       {"symbol": {"type": "string"}}, ["symbol"],
                       lambda db, a: graph.context(db, a["symbol"])),
    "impact": ("Blast radius of changing a symbol: every function that transitively calls it, "
               "the modules involved and the tests to run.",
               {"symbol": {"type": "string"}, "depth": {"type": "integer", "default": 6}},
               ["symbol"], lambda db, a: graph.impact(db, a["symbol"], a.get("depth", 6))),
    "call_path": ("Shortest call chain from one symbol to another (how does A reach B?).",
                  {"source": {"type": "string"}, "target": {"type": "string"}},
                  ["source", "target"],
                  lambda db, a: graph.path_between(db, a["source"], a["target"])),
    "tests_for_change": ("Given changed file paths (relative to repo root), return the minimal "
                         "set of tests to run and ready-made pytest arguments.",
                         {"files": {"type": "array", "items": {"type": "string"}}}, ["files"],
                         lambda db, a: graph.tests_for_files(db, a["files"])),
    "risk_report": ("Hotspots (most depended-on code), untested-but-depended-on code, "
                    "unused functions and import cycles.", {}, [],
                    lambda db, a: {"hotspots": graph.hotspots(db), "untested": graph.untested(db),
                                   "unused": graph.unused(db),
                                   "import_cycles": graph.import_cycles(db)}),
    "read_cypher": ("Run a read-only Cypher query against the code graph. Labels: Module, Class, "
                    "Function, Test. Relationships: IMPORTS, DEFINES, HAS_METHOD, INHERITS, "
                    "CALLS{how,line}. Node keys: id, name, module, path, line, doc, is_test.",
                    {"statement": {"type": "string"}, "params": {"type": "object"}},
                    ["statement"],
                    lambda db, a: graph.read_cypher(db, a["statement"], a.get("params"))),
}


def _tool_list():
    return [{"name": n, "description": d,
             "inputSchema": {"type": "object", "properties": p, "required": r}}
            for n, (d, p, r, _) in TOOLS.items()]


def serve(db_path: str):
    db = graph.open_db(db_path, read_only=True)
    out = sys.stdout

    def send(msg):
        out.write(json.dumps(msg, default=str) + "\n")
        out.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        mid, method = req.get("id"), req.get("method")
        if mid is None:  # notification (e.g. notifications/initialized)
            continue
        if method == "initialize":
            result = {"protocolVersion": req.get("params", {}).get("protocolVersion", "2025-06-18"),
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "blast-radius", "version": "0.1.0"}}
        elif method == "tools/list":
            result = {"tools": _tool_list()}
        elif method == "tools/call":
            name = req["params"]["name"]
            args = req["params"].get("arguments") or {}
            try:
                data = TOOLS[name][3](db, args)
                result = {"content": [{"type": "text", "text": json.dumps(data, indent=1, default=str)}]}
            except Exception as e:  # errors go back to the agent so it can self-correct
                result = {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}],
                          "isError": True}
        elif method == "ping":
            result = {}
        else:
            send({"jsonrpc": "2.0", "id": mid,
                  "error": {"code": -32601, "message": f"Unknown method {method}"}})
            continue
        send({"jsonrpc": "2.0", "id": mid, "result": result})
