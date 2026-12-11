# Blast Radius: 60-second demo script

**Length:** 60 seconds, about 130 words of narration, which leaves room to pause on the key numbers.
**Format:** screen recording with voice-over. All output shown is real output from the demo app.
For the full 3-minute version, see [demo-video-script.md](demo-video-script.md).

## Before you hit record

- [ ] Repo root, `source .venv/bin/activate`, `blast index examples/shop`, `blast viz`.
- [ ] Open `blast-radius.html` in a browser tab and `examples/shop/shop/money.py` in your editor.
- [ ] Terminal: 18pt or larger font, prompt set to `$ `, then `clear`.
- [ ] Agent shot: record it separately beforehand (see 0:38) and cut it in.

---

### 0:00 to 0:08 · Hook

**Screen:** `round_cents` in the editor.

> "This three-line rounding helper. If I change it, what breaks? Grep can't tell you."

### 0:08 to 0:22 · The blast radius

**Screen:** terminal.

```bash
blast impact round_cents
```
```
13 functions in 6 modules depend on shop.money.round_cents; 5 tests exercise it.
```
```bash
blast path checkout round_cents
```
```
shop.checkout.checkout
  └─ shop.cart.Cart.total   (line 9)
    └─ shop.money.round_cents   (line 40)
```

> "Blast Radius turns a Python repo into a graph in Relate, Neo4j's embedded graph database. One
> traversal finds 13 dependent functions across 6 modules, the 5 tests that cover them, and
> exactly how checkout reaches it."

**Caption:** `(:Function)-[:CALLS*1..6]->(round_cents)`

### 0:22 to 0:32 · The map

**Screen:** browser. Search `round_cents` (it lights up), then `refund_card` (red: **0 tests**).

> "The interactive map shows it visually, and it found a blind spot: refund_card moves money, and
> no test reaches it."

### 0:32 to 0:38 · CI

```bash
blast tests shop/tax.py
```
```
2 of 5 tests cover 1 symbol in 1 changed file
```

> "For CI, it picks only the tests a diff can affect."

### 0:38 to 0:50 · An agent

**Screen:** a coding agent with the MCP server connected. Prompt: *"What breaks if I change
`tax_for`? Use the blast-radius tools."* Show the tool call and the answer: 3 functions,
2 tests.

> "And coding agents get it over MCP: one read-only call instead of a dozen greps."

### 0:50 to 1:00 · Relate and close

**Screen:** the map, with captions:
`Relate · single-file store · no server`
`github.com/mkchoithani/relate-neo4j-hackathon`

> "It's all one Relate file that indexes in under a second, and the terminal, agents and CI read
> it side by side. Blast Radius: see what breaks before you change it."

---

## Tips for the short cut

- Paste commands rather than typing them; there's no time for live typing.
- Speed up the agent shot (1.5x to 2x) if it runs long, but hold the final answer on screen for 2 seconds.
- Highlight the three numbers that carry the story: **13 functions**, **0 tests**, **2 of 5**.

## Rendered version

`python scripts/make_demo_video.py` builds this 60-second cut as `blast-radius-demo.mp4` (1080p,
narrated, subtitled) from real command output. It needs macOS (`say`), ffmpeg, Google Chrome and
`pip install pillow`.
