"""Parse a Python codebase into nodes and relationships (no database here).

The indexer is deliberately dependency-free: it uses the stdlib `ast` module
and produces plain dicts that `graph.load()` writes into Relate.

Node kinds
  Module   {id, path, loc}
  Class    {id, name, module, path, line, loc, doc}
  Function {id, name, module, path, line, end_line, loc, doc, is_test}
           (test functions also get the extra label :Test)

Relationship kinds
  (Module)-[:IMPORTS]->(Module)
  (Module)-[:DEFINES]->(Class|Function)
  (Class)-[:HAS_METHOD]->(Function)
  (Class)-[:INHERITS]->(Class)
  (Function)-[:CALLS {how, line}]->(Function|Class)
      how = local | import | self | typed | attr-unique | name-unique
"""
from __future__ import annotations

import ast
import os
from dataclasses import dataclass, field

# Method names that builtins already have: `x.append(...)` almost never means
# "the one user-defined method called append", so never guess those.
BUILTIN_METHODS = {m for t in (str, bytes, list, dict, set, frozenset, tuple, int, float,
                               __import__("io").TextIOWrapper, __import__("io").BytesIO)
                   for m in dir(t) if not m.startswith("_")}

BUILTIN_NAMES = set(dir(__import__("builtins")))

SKIP_DIRS = {".git", ".venv", "venv", "env", "__pycache__", "node_modules",
             "build", "dist", ".tox", ".mypy_cache", ".pytest_cache", "site-packages"}


@dataclass
class CodeGraph:
    modules: list = field(default_factory=list)
    classes: list = field(default_factory=list)
    functions: list = field(default_factory=list)
    edges: dict = field(default_factory=lambda: {
        "IMPORTS": [], "DEFINES": [], "HAS_METHOD": [], "INHERITS": [], "CALLS": []})


def _module_name(root: str, path: str) -> str:
    rel = os.path.relpath(path, root)[:-3].replace(os.sep, ".")
    if rel.endswith(".__init__"):
        rel = rel[: -len(".__init__")]
    return rel or "__init__"


def _dotted(node: ast.AST) -> str | None:
    """`a.b.c(...)` -> 'a.b.c'; anything not a plain name chain -> None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def _doc(node) -> str:
    d = ast.get_docstring(node) or ""
    return d.strip().splitlines()[0][:200] if d.strip() else ""


def _is_test_file(path: str) -> bool:
    b = os.path.basename(path)
    return b.startswith("test_") or b.endswith("_test.py") or f"{os.sep}tests{os.sep}" in path


class _ModuleVisitor:
    def __init__(self, root, path, modname, is_pkg):
        self.root, self.path, self.mod, self.is_pkg = root, path, modname, is_pkg
        self.aliases: dict[str, str] = {}      # local name -> dotted target
        self.local_defs: dict[str, str] = {}   # top-level name -> node id
        self.classes, self.functions, self.raw_calls, self.bases = [], [], [], []
        self.imports: set[str] = set()
        self.var_types: dict[str, dict[str, str]] = {}  # fid -> {var: dotted class name}

    def _resolve_relative(self, level: int, module: str | None) -> str:
        pkg = self.mod.split(".")
        if not self.is_pkg:
            pkg = pkg[:-1]
        if level > 1:
            pkg = pkg[: len(pkg) - (level - 1)]
        base = ".".join(pkg)
        return f"{base}.{module}" if module and base else (module or base)

    def run(self, tree: ast.Module):
        for node in tree.body:
            self._top(node)
        # imports can also live inside functions
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                self._import(node)

    def _import(self, node):
        if isinstance(node, ast.Import):
            for a in node.names:
                self.imports.add(a.name)
                if a.asname:
                    self.aliases[a.asname] = a.name
                else:
                    self.aliases.setdefault(a.name.split(".")[0], a.name.split(".")[0])
        else:
            base = self._resolve_relative(node.level, node.module) if node.level else (node.module or "")
            self.imports.add(base)
            for a in node.names:
                if a.name == "*":
                    continue
                self.aliases[a.asname or a.name] = f"{base}.{a.name}" if base else a.name
                self.imports.add(f"{base}.{a.name}")

    def _top(self, node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self._func(node, None)
        elif isinstance(node, ast.ClassDef):
            cid = f"{self.mod}.{node.name}"
            self.local_defs[node.name] = cid
            self.classes.append({
                "id": cid, "name": node.name, "module": self.mod, "path": self._rel(),
                "line": node.lineno, "loc": (node.end_lineno or node.lineno) - node.lineno + 1,
                "doc": _doc(node)})
            for b in node.bases:
                d = _dotted(b)
                if d:
                    self.bases.append((cid, d))
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self._func(sub, node.name)

    def _rel(self):
        return os.path.relpath(self.path, self.root)

    def _func(self, node, cls):
        fid = f"{self.mod}.{cls}.{node.name}" if cls else f"{self.mod}.{node.name}"
        if not cls:
            self.local_defs[node.name] = fid
        is_test = node.name.startswith("test") and _is_test_file(self.path)
        self.functions.append({
            "id": fid, "name": node.name, "module": self.mod, "path": self._rel(),
            "cls": f"{self.mod}.{cls}" if cls else None,
            "line": node.lineno, "end_line": node.end_lineno or node.lineno,
            "loc": (node.end_lineno or node.lineno) - node.lineno + 1,
            "doc": _doc(node), "is_test": is_test})
        # Cheap local type inference: `c = Cart(...)`, `cart: Cart`, `def f(cart: Cart)`.
        types = self.var_types.setdefault(fid, {})
        for a in node.args.args + node.args.kwonlyargs:
            d = _dotted(a.annotation) if a.annotation is not None else None
            if d:
                types[a.arg] = d
        for sub in ast.walk(node):
            if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and \
                    isinstance(sub.targets[0], ast.Name) and isinstance(sub.value, ast.Call):
                d = _dotted(sub.value.func)
                if d:
                    types[sub.targets[0].id] = d
            elif isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                d = _dotted(sub.annotation)
                if d:
                    types[sub.target.id] = d
            if isinstance(sub, ast.Call):
                d = _dotted(sub.func)
                if d:
                    self.raw_calls.append((fid, cls, d, sub.lineno))


def index_repo(root: str) -> CodeGraph:
    root = os.path.abspath(root)
    visitors = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dirpath, fn)
            try:
                src = open(path, encoding="utf-8").read()
                tree = ast.parse(src, filename=path)
            except (SyntaxError, UnicodeDecodeError):
                continue
            v = _ModuleVisitor(root, path, _module_name(root, path), fn == "__init__.py")
            v.loc = src.count("\n") + 1
            v.run(tree)
            visitors.append(v)

    g = CodeGraph()
    mod_ids = {v.mod for v in visitors}
    class_ids = {c["id"] for v in visitors for c in v.classes}
    func_ids = {f["id"] for v in visitors for f in v.functions}
    all_ids = class_ids | func_ids
    by_name: dict[str, list[str]] = {}
    methods_by_name: dict[str, list[str]] = {}
    for v in visitors:
        for f in v.functions:
            if not f["cls"]:  # a bare `foo()` can only reach a top-level function
                by_name.setdefault(f["name"], []).append(f["id"])
            if f["cls"]:
                methods_by_name.setdefault(f["name"], []).append(f["id"])
        for c in v.classes:
            by_name.setdefault(c["name"], []).append(c["id"])

    def lookup(target: str) -> str | None:
        """Map a dotted import target to a known node id, following re-exports."""
        if target in all_ids:
            return target
        # `pkg.func` where func is re-exported from pkg/__init__ via `from .x import func`
        head, _, last = target.rpartition(".")
        if head in mod_ids:
            for v in visitors:
                if v.mod == head and last in v.aliases and v.aliases[last] != target:
                    return lookup(v.aliases[last])
        return None

    # resolve base classes first so `self.x()` and typed calls can walk inheritance
    bases_of: dict[str, list[str]] = {}
    for v in visitors:
        for cid, base in v.bases:
            head = base.split(".")[0]
            tgt = v.local_defs.get(base) or (
                lookup(v.aliases[head] + base[len(head):]) if head in v.aliases else None)
            if tgt in class_ids:
                bases_of.setdefault(cid, []).append(tgt)

    for v in visitors:
        g.modules.append({"id": v.mod, "path": os.path.relpath(v.path, root), "loc": v.loc})
        g.classes += v.classes
        g.functions += v.functions
        imported = set()
        for imp in sorted(v.imports):
            # longest prefix that is a module of this repo
            parts = imp.split(".")
            for i in range(len(parts), 0, -1):
                cand = ".".join(parts[:i])
                if cand in mod_ids and cand != v.mod:
                    if cand not in imported:
                        imported.add(cand)
                        g.edges["IMPORTS"].append({"src": v.mod, "dst": cand})
                    break
        for c in v.classes:
            g.edges["DEFINES"].append({"src": v.mod, "dst": c["id"]})
        for f in v.functions:
            if f["cls"]:
                g.edges["HAS_METHOD"].append({"src": f["cls"], "dst": f["id"]})
            else:
                g.edges["DEFINES"].append({"src": v.mod, "dst": f["id"]})

        seen = set()
        for fid, cls, d, line in v.raw_calls:
            head, _, rest = d.partition(".")
            tgt, how = None, None
            if not rest and head in v.local_defs:
                tgt, how = v.local_defs[head], "local"
            elif head in ("self", "cls") and cls and rest and "." not in rest:
                own = f"{v.mod}.{cls}"
                for c in [own] + bases_of.get(own, []):
                    if f"{c}.{rest}" in func_ids:
                        tgt, how = f"{c}.{rest}", "self"
                        break
            elif head in v.var_types.get(fid, {}) and rest and "." not in rest:
                tname = v.var_types[fid][head]
                cls_id = v.local_defs.get(tname) or (
                    lookup(v.aliases[tname.split(".")[0]] + tname[len(tname.split(".")[0]):])
                    if tname.split(".")[0] in v.aliases else None)
                for c in ([cls_id] + bases_of.get(cls_id, [])) if cls_id in class_ids else []:
                    if f"{c}.{rest}" in func_ids:
                        tgt, how = f"{c}.{rest}", "typed"
                        break
            elif head in v.aliases:
                tgt = lookup(v.aliases[head] + ("." + rest if rest else ""))
                how = "import"
            if tgt is None and rest:
                meth = d.rsplit(".", 1)[1]
                cands = methods_by_name.get(meth, [])
                if len(cands) == 1 and not meth.startswith("__") and meth not in BUILTIN_METHODS:
                    tgt, how = cands[0], "attr-unique"
            if tgt is None and not rest:
                cands = by_name.get(head, [])
                if len(cands) == 1 and head not in BUILTIN_NAMES:
                    tgt, how = cands[0], "name-unique"
            if tgt and tgt != fid and (fid, tgt) not in seen:
                seen.add((fid, tgt))
                g.edges["CALLS"].append({"src": fid, "dst": tgt, "how": how, "line": line})
    for cid, bases in bases_of.items():
        for b in bases:
            g.edges["INHERITS"].append({"src": cid, "dst": b})
    return g
