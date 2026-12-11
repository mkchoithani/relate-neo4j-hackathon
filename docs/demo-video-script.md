# Blast Radius: demo video script

**Length:** about 2:50 (Devpost asks for 3 minutes or less).
**Format:** screen recording with voice-over. Terminal on the left, browser or editor on the right.
**Every output shown below is real output from the demo app.** Read the narration at a calm
pace; each scene's word count fits its time slot.

---

## Before you hit record

- [ ] From the repo root: `source .venv/bin/activate`, then run `blast index examples/shop` once so `.blast/graph.rl` exists.
- [ ] Run `blast viz` to generate `blast-radius.html` and open it in a browser tab (don't click anything yet).
- [ ] Open `examples/shop/shop/money.py` in your editor.
- [ ] Terminal: large font (18pt or more), dark theme, short prompt (e.g. `export PS1='$ '`), and run `clear`.
- [ ] For the agent scene: register the MCP server once with `claude mcp add blast-radius -- blast --db .blast/graph.rl mcp`, then start a fresh agent session in the repo root.
- [ ] Rehearse the agent scene once. Agent wording varies from run to run, so record a few takes and keep the clearest one.

---

## Scene 1 · Hook (0:00 to 0:15)

**Screen:** the editor showing `round_cents` in `money.py`.

```python
def round_cents(amount: float) -> float:
    """Round to whole cents, half up."""
    return int(amount * 100 + 0.5) / 100
```

**Voice-over:**
> "This is a three-line rounding helper. If I change it, what breaks? It's the most expensive
> small question in software, and today we answer it with grep."

---

## Scene 2 · The problem (0:15 to 0:35)

**Screen:** terminal.

```bash
grep -rn "round_cents(" examples/shop/shop
```

**Output (6 lines; let it sit for a second):**
```
examples/shop/shop/discounts.py:14:    return round_cents(min(points // 100, subtotal * 0.2))
examples/shop/shop/cart.py:30:        return round_cents(sum(i.price * i.qty for i in self.items))
examples/shop/shop/cart.py:40:        return round_cents(net + tax_for(net, self.region))
examples/shop/shop/checkout.py:21:    return refund_card(charge_id, round_cents(amount * fraction))
examples/shop/shop/money.py:11:    return round_cents(amount * rate)
examples/shop/shop/money.py:16:    return f"{round_cents(amount):.2f} {currency}"
```

**Voice-over:**
> "Grep finds the lines that mention it. But checkout never mentions round_cents, and it still
> changes what every customer pays. The real answer isn't text. It's a chain of relationships:
> who calls whom, transitively, and which tests cover it."

---

## Scene 3 · Index into Relate (0:35 to 0:55)

**Screen:** terminal.

```bash
blast index examples/shop
```

```
Indexed examples/shop into .blast/graph.rl in 0.04s
  nodes: Class 2, Function 22, Module 11, Repo 1, Test 5
  relationships: CALLS 34, DEFINES 20, HAS_METHOD 4, IMPORTS 14
```

**Voice-over:**
> "Blast Radius parses a Python repo into a graph of modules, classes, functions, tests and
> calls, and stores it in Relate, the embedded graph database from Neo4j. No server, no signup.
> Just pip install, and the whole graph is one file."

**On-screen caption:** `pip install relate-db` · single-file store: `.blast/graph.rl`

---

## Scene 4 · The blast radius (0:55 to 1:20)

**Screen:** terminal.

```bash
blast impact round_cents
```

```
13 functions in 6 modules depend on shop.money.round_cents; 5 tests exercise it.

Affected code (13)
  • shop.cart.Cart.subtotal  (1 hop, shop/cart.py:28)
  • shop.cart.Cart.total  (1 hop, shop/cart.py:37)
  …
  • shop.checkout.checkout  (2 hops, shop/checkout.py:7)
  • shop.reports.tax_summary  (2 hops, shop/reports.py:6)
  …
Tests to run (5)
```

Then:

```bash
blast path checkout round_cents
```

```
shop.checkout.checkout reaches shop.money.round_cents in 2 hops:
  shop.checkout.checkout
    └─ shop.cart.Cart.total   (line 9)
      └─ shop.money.round_cents   (line 40)
```

**Voice-over:**
> "Grep found 6 lines. The graph finds 13 dependent functions across 6 modules, including
> checkout and the tax report, two hops away, plus the 5 tests that exercise it. And it shows
> exactly how checkout reaches it. That's one variable-length Cypher traversal over the CALLS
> relationship."

**On-screen caption:** `MATCH (c:Function)-[:CALLS*1..6]->(s) RETURN c, min(length(p))`

---

## Scene 5 · The map (1:20 to 1:40)

**Screen:** browser tab with `blast-radius.html`.

1. Type `round_cents` in the search box. The radius lights up orange and the tests green. The sidebar shows **13 dependents · 6 modules · 5 tests**.
2. Type `refund_card`. The sidebar shows **0 tests** in red and "No test reaches this. Changing it is a blind spot."

**Voice-over:**
> "For people, there's an interactive map: one HTML file, nothing to install. Search a function
> and its blast radius lights up. And look at refund_card: it moves real money, and no test
> reaches it. The graph found a blind spot."

---

## Scene 6 · Smarter CI (1:40 to 1:55)

**Screen:** terminal.

```bash
blast tests shop/tax.py
```

```
2 of 5 tests cover 1 symbol in 1 changed file

pytest tests/test_cart.py::test_total_with_coupon tests/test_checkout.py::test_checkout_receipt
```

**Voice-over:**
> "For CI: give it a diff, and it walks from the changed code back to the tests that can reach it.
> Here it picks 2 tests out of 5, ready to paste into pytest. With --git it reads the diff for
> you, and there's a GitHub Actions workflow in the repo."

---

## Scene 7 · An agent uses the graph (1:55 to 2:30)

**Screen:** a coding-agent session with the `blast-radius` MCP server connected.

**Type this prompt:**
> I want to change how `tax_for` rounds. What will that affect, and which tests should I run?
> Use the blast-radius tools.

**What to show:** the agent calls `symbol_context` or `impact`. The answer should name
`Cart.total`, `tax_summary` and `checkout`, and the 2 tests. Real numbers: 3 functions in 3
modules; tests `test_total_with_coupon` and `test_checkout_receipt`. Zoom or highlight the tool
call when it appears.

**Optional beat (5 seconds):** ask the agent to run `CREATE (:Oops)` through `read_cypher`. It
gets back `WriteOnReadOnlyAccessDatabase`.

**Voice-over:**
> "For AI agents, Blast Radius is an MCP server. Instead of grepping and opening file after file,
> the agent makes one call and gets the source, the callers, the callees and the covering tests.
> The server opens the graph read-only, so agents can run any Cypher they like, but they can't
> change the graph."

---

## Scene 8 · How it uses Relate (2:30 to 2:45)

**Screen:** the README section "How it uses Relate", or a simple slide:

```
Mode: single file (.rl)
  • one process writes it once, when you run blast index
  • CLI + MCP server + CI read it, all read_only=True, at the same time
  • commit it, cache it in CI, hand it to an agent, rebuild it in under a second
Relate features: variable-length paths · shortestPath · EXISTS subqueries
                 full-text index · vector similarity · multi-label nodes
```

**Voice-over:**
> "Why a single file? A code graph is written once and read many times. Several read-only
> processes can share one Relate file, so my terminal, an agent and CI all query the same graph.
> It indexes pytest's own source, 2,200 symbols, in under a second."

---

## Scene 9 · Close (2:45 to 2:55)

**Screen:** the map with `round_cents` selected, with the repo URL on top.

**Voice-over:**
> "Blast Radius: see what breaks before you change it. Built on Relate. The code, the docs and a
> ready-to-query graph are on GitHub."

**On-screen caption:** `github.com/mkchoithani/relate-neo4j-hackathon`

---

## If you need a 60-second cut

Keep Scenes 1, 4 (impact only), 5 (`round_cents` only), 7 (with no optional beat) and 9.
Trim the narration to the first sentence of each.

## Recording tips

- Record each scene as its own clip; it's far easier to retake one scene than the whole video.
- Type commands live but at a steady pace, or paste them. Pause about 1 second after each output before talking over it.
- Use zoom or a highlight box on the key numbers: **6 lines vs 13 functions**, **0 tests**, **2 of 5**.
- Keep background music quiet or leave it out. Judges watch with the sound on.
