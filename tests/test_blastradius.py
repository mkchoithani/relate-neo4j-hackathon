"""End-to-end tests: index the example shop into a temporary Relate file and
check the relationship answers against what we know about the code."""
import json
import os
import subprocess
import sys

import pytest

from blastradius import graph, indexer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOP = os.path.join(ROOT, "examples", "shop")


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("g") / "shop.rl")
    graph.load(path, indexer.index_repo(SHOP), SHOP)
    conn = graph.open_db(path, read_only=True)
    yield conn
    conn.close()


def test_summary_counts(db):
    s = graph.summary(db)
    assert s["nodes"]["Test"] == 5
    assert s["nodes"]["Class"] == 2
    assert s["relationships"]["CALLS"] > 20


def test_impact_of_core_helper_reaches_everything(db):
    d = graph.impact(db, "round_cents")
    ids = {r["id"] for r in d["affected_functions"]}
    assert "shop.checkout.checkout" in ids          # 2 hops away, through Cart.total
    assert "shop.reports.tax_summary" in ids        # through tax_for -> apply_rate
    assert len(d["tests_to_run"]) == 5


def test_class_impact_includes_method_callers(db):
    d = graph.impact(db, "shop.cart.Cart")
    assert "shop.checkout.checkout" in {r["id"] for r in d["affected_functions"]}


def test_typed_call_resolution(db):
    # `c = Cart(); c.add(...)` in a test resolves to Cart.add through local type inference
    callers = {r["id"]: r["how"] for r in graph.callers(db, "Cart.add")["callers"]}
    assert callers["tests.test_cart.test_subtotal"] == "typed"


def test_shortest_call_path(db):
    d = graph.path_between(db, "checkout", "round_cents")
    assert d["chain"] == ["shop.checkout.checkout", "shop.cart.Cart.total", "shop.money.round_cents"]


def test_tests_for_changed_file(db):
    d = graph.tests_for_files(db, ["shop/tax.py"])
    assert {t["id"] for t in d["tests"]} == {
        "tests.test_cart.test_total_with_coupon", "tests.test_checkout.test_checkout_receipt"}


def test_risk_report_finds_blind_spots(db):
    assert "shop.payments.refund_card" in {r["id"] for r in graph.untested(db)}
    assert "shop.discounts.legacy_discount" in {r["id"] for r in graph.unused(db)}


def test_find_is_hybrid(db):
    assert graph.find(db, "refund")[0]["id"] in {"shop.payments.refund_card", "shop.checkout.partial_refund"}


def test_ambiguous_and_missing_symbols_explain_themselves(db):
    with pytest.raises(LookupError, match="find"):
        graph.impact(db, "does_not_exist")


def test_graph_is_read_only_for_agents(db):
    with pytest.raises(Exception, match="read-only"):
        graph.read_cypher(db, "CREATE (:Oops)")


def test_mcp_server_roundtrip(tmp_path):
    path = str(tmp_path / "shop.rl")
    graph.load(path, indexer.index_repo(SHOP), SHOP)
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "impact", "arguments": {"symbol": "tax_for"}}},
    ]
    out = subprocess.run([sys.executable, "-m", "blastradius", "--db", path, "mcp"],
                         input="\n".join(json.dumps(m) for m in msgs) + "\n",
                         capture_output=True, text=True, cwd=ROOT, timeout=60).stdout
    replies = {r["id"]: r for r in map(json.loads, out.splitlines())}
    assert "impact" in {t["name"] for t in replies[2]["result"]["tools"]}
    body = json.loads(replies[3]["result"]["content"][0]["text"])
    assert body["symbol"] == "shop.tax.tax_for" and len(body["tests_to_run"]) == 2


def test_ambiguous_name_lists_candidates(tmp_path):
    src = tmp_path / "repo"
    src.mkdir()
    (src / "app.py").write_text("class User:\n    def save(self): pass\n\n"
                                "class Order:\n    def save(self): pass\n")
    path = str(tmp_path / "g.rl")
    graph.load(path, indexer.index_repo(str(src)), str(src))
    conn = graph.open_db(path, read_only=True)
    with pytest.raises(LookupError, match=r"ambiguous: app\.(User|Order)\.save, app\.(User|Order)\.save"):
        graph.impact(conn, "save")
    conn.close()
