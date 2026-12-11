"""Build the 60-second demo video (1920x1080 MP4) from real output.

Everything on screen is produced live by this script: it runs the `blast`
commands against data/shop.rl, calls the MCP server, screenshots the HTML map
in headless Chrome, narrates with macOS `say` and assembles it with ffmpeg.

Requirements: macOS (`say`), ffmpeg, Google Chrome, `pip install pillow`.
Run from the repo root:  python scripts/make_demo_video.py [--out demo.mp4]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 30
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "data", "shop.rl")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
VOICE, RATE = "Samantha", "168"

BG, PANEL, LINE = (15, 17, 21), (23, 26, 33), (42, 47, 58)
TXT, MUT = (230, 232, 238), (139, 147, 167)
ORANGE, GREEN, RED, BLUE, PURPLE = (242, 153, 74), (63, 179, 127), (255, 93, 93), (91, 141, 239), (176, 124, 240)

MONO = "/System/Library/Fonts/Menlo.ttc"
SANS = "/System/Library/Fonts/HelveticaNeue.ttc"


def font(path, size, bold=False):
    return ImageFont.truetype(path, size, index=1 if bold else 0)


F_MONO, F_MONO_B = font(MONO, 28), font(MONO, 28, True)
LH = 34  # terminal line height
F_SMALL = font(MONO, 26)
F_SUB = font(SANS, 38)
F_TAG = font(SANS, 30, True)
F_H1, F_H2, F_BODY = font(SANS, 110, True), font(SANS, 46), font(SANS, 36)

# (scene, narration) - the 60-second script, read by `say`
NARRATION = [
    ("hook", "This three-line rounding helper. If I change it, what breaks? Grep can't tell you."),
    ("impact", "Blast Radius turns a Python repo into a graph in Relate, Neo4j's embedded graph "
               "database. One traversal finds thirteen dependent functions across six modules, the "
               "five tests that cover them, and exactly how checkout reaches it."),
    ("map", "The interactive map shows it visually. And it found a blind spot: refund card moves "
            "money, and no test reaches it."),
    ("ci", "For CI, it picks only the tests a diff can affect."),
    ("mcp", "And coding agents get it over MCP: one read-only call, instead of a dozen greps."),
    ("close", "It's all one Relate file that indexes in under a second, and the terminal, agents, "
              "and CI read it side by side. Blast Radius: see what breaks before you change it."),
]
LEAD, TAIL = 0.5, 1.0  # silence before / after each narration segment


# --------------------------------------------------------------------------- #
# gather real material
# --------------------------------------------------------------------------- #
def blast(*args) -> str:
    return subprocess.run([sys.executable, "-m", "blastradius", "--db", DB, *args], cwd=ROOT,
                          capture_output=True, text=True, check=True).stdout.rstrip("\n")


def shorten(lines: list[str], keep: int) -> list[str]:
    """Keep the first `keep` bullets of each list so the headline stays on screen;
    say how many were left out instead of hiding it."""
    out, n = [], 0
    for ln in lines:
        if ln.lstrip().startswith("•"):
            n += 1
            if n > keep:
                continue
        else:
            if n > keep:
                out.append(f"  … {n - keep} more")
            n = 0
        out.append(ln)
    if n > keep:
        out.append(f"  … {n - keep} more")
    return out


def sentence_chunks(text: str, limit: int = 140) -> list[str]:
    import re
    parts = re.split(r"(?<=[.?!])\s+", text)
    chunks = [""]
    for p in parts:
        if chunks[-1] and len(chunks[-1]) + len(p) + 1 > limit:
            chunks.append(p)
        else:
            chunks[-1] = (chunks[-1] + " " + p).strip()
    return chunks


def mcp_impact(symbol: str) -> dict:
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "impact", "arguments": {"symbol": symbol}}}]
    out = subprocess.run([sys.executable, "-m", "blastradius", "--db", DB, "mcp"], cwd=ROOT,
                         input="\n".join(map(json.dumps, msgs)) + "\n",
                         capture_output=True, text=True, check=True).stdout
    reply = json.loads(out.splitlines()[-1])
    return json.loads(reply["result"]["content"][0]["text"])


def map_shots(tmp: str) -> dict:
    html = os.path.join(tmp, "map.html")
    subprocess.run([sys.executable, "-m", "blastradius", "--db", DB, "viz", "--out", html],
                   cwd=ROOT, check=True, capture_output=True)
    shots = {}
    for q in ("round_cents", "refund_card"):
        png = os.path.join(tmp, f"map_{q}.png")
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=1", f"--window-size={W},{H}",
                        "--virtual-time-budget=5000", f"--user-data-dir={tmp}/chrome",
                        f"--screenshot={png}", f"file://{html}#{q}"],
                       check=True, capture_output=True)
        shots[q] = Image.open(png).convert("RGB").resize((W, H))
    return shots


def narrate(tmp: str) -> list[tuple[str, str, float, str]]:
    out = []
    for i, (scene, text) in enumerate(NARRATION):
        aiff = os.path.join(tmp, f"n{i}.aiff")
        subprocess.run(["say", "-v", VOICE, "-r", RATE, "-o", aiff, text], check=True)
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                    "-of", "csv=p=0", aiff], capture_output=True, text=True,
                                   check=True).stdout)
        out.append((scene, text, dur, aiff))
    return out


# --------------------------------------------------------------------------- #
# drawing helpers
# --------------------------------------------------------------------------- #
def canvas():
    return Image.new("RGB", (W, H), BG)


def tag(d, text, color=ORANGE, xy=(80, 60)):
    w = d.textlength(text, font=F_TAG)
    x, y = xy
    d.rounded_rectangle((x, y, x + w + 40, y + 56), 28, fill=PANEL, outline=color, width=2)
    d.text((x + 20, y + 11), text, font=F_TAG, fill=color)


def badge(d, text, y=60):
    w = d.textlength(text, font=F_SMALL)
    x = W - 80 - w - 40
    d.rounded_rectangle((x, y, x + w + 40, y + 56), 12, fill=PANEL, outline=LINE, width=2)
    d.text((x + 20, y + 13), text, font=F_SMALL, fill=TXT)


def subtitle(img, text):
    if not text:
        return
    d = ImageDraw.Draw(img, "RGBA")
    lines = textwrap.wrap(text, 70)
    h = 56 * len(lines) + 30
    y0 = H - 50 - h
    d.rounded_rectangle((W / 2 - 820, y0, W / 2 + 820, y0 + h), 18, fill=(0, 0, 0, 185))
    for i, ln in enumerate(lines):
        w = d.textlength(ln, font=F_SUB)
        d.text((W / 2 - w / 2, y0 + 16 + i * 56), ln, font=F_SUB, fill=TXT)


def window(d, title, box=(80, 150, W - 80, H - 195)):
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, 16, fill=PANEL, outline=LINE, width=2)
    d.rounded_rectangle((x0, y0, x1, y0 + 52), 16, fill=(30, 34, 43))
    d.rectangle((x0, y0 + 36, x1, y0 + 52), fill=(30, 34, 43))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse((x0 + 22 + i * 30, y0 + 18, x0 + 38 + i * 30, y0 + 34), fill=c)
    w = d.textlength(title, font=F_SMALL)
    d.text(((x0 + x1) / 2 - w / 2, y0 + 12), title, font=F_SMALL, fill=MUT)
    return x0 + 36, y0 + 80


def color_for(line: str):
    s = line.strip()
    if s.startswith("$"):
        return GREEN
    if "depend on" in s or "depends on" in s or " of " in s and "tests cover" in s:
        return ORANGE
    if s.startswith(("Affected", "Tests to run", "pytest")):
        return BLUE if not s.startswith("pytest") else TXT
    if s.startswith("└─") or "reaches" in s:
        return TXT
    return TXT


def terminal(t, script, title="zsh — blast"):
    """script: list of (start_time, command, output_lines). Types commands, then prints output."""
    img = canvas()
    d = ImageDraw.Draw(img)
    x, y = window(d, title)
    lines = []
    for start, cmd, out in script:
        if t < start:
            break
        if cmd is None:          # clear screen
            lines = []
            continue
        typed = int((t - start) * 28)
        lines.append(("$ " + cmd[:typed], GREEN, typed < len(cmd)))
        done = start + len(cmd) / 28 + 0.35
        if t >= done:
            shown = int((t - done) * 40) + 1
            lines.pop()
            lines.append(("$ " + cmd, GREEN, False))
            lines += [(ln, color_for(ln), False) for ln in out[:shown]]
    max_lines = (H - 195 - y - 10) // LH
    for i, (ln, col, cursor) in enumerate(lines[-max_lines:]):
        d.text((x, y + i * LH), ln, font=F_MONO_B if col == ORANGE else F_MONO, fill=col)
        if cursor:
            cx = x + d.textlength(ln, font=F_MONO)
            d.rectangle((cx + 4, y + i * LH + 3, cx + 19, y + i * LH + 31), fill=TXT)
    return img


# --------------------------------------------------------------------------- #
# scenes: each returns frame(t) for 0 <= t < duration
# --------------------------------------------------------------------------- #
CODE = [("def ", PURPLE), ("round_cents", BLUE), ("(amount: float) -> float:", TXT)]


def scene_hook(t, dur):
    img = canvas()
    d = ImageDraw.Draw(img)
    x, y = window(d, "examples/shop/shop/money.py", box=(260, 190, W - 260, 620))
    src = open(os.path.join(ROOT, "examples/shop/shop/money.py")).read().splitlines()[3:6]
    for i, ln in enumerate(src):
        d.text((x - 10, y + 40 + i * 52), f"{i + 4:>2}", font=F_MONO, fill=MUT)
        col = TXT if i else BLUE
        d.text((x + 60, y + 40 + i * 52), ln, font=F_MONO_B if i == 0 else F_MONO, fill=col)
    if t > 1.2:
        q = "If I change this, what breaks?"
        w = d.textlength(q, font=F_H2)
        d.text((W / 2 - w / 2, 690), q, font=F_H2, fill=ORANGE)
    tag(d, "Blast Radius · built on Relate")
    return img


def scene_impact(t, dur, impact, path):
    split = dur * 0.56
    if t < split:
        img = terminal(t, [(0.3, "blast impact round_cents", impact)])
    else:
        img = terminal(t - split, [(0.2, "blast path checkout round_cents", path)])
    d = ImageDraw.Draw(img)
    tag(d, "Impact: every caller, transitively")
    badge(d, "(:Function)-[:CALLS*1..6]->(round_cents)")
    return img


def scene_map(t, dur, shots):
    a, b = shots["round_cents"], shots["refund_card"]
    cut = dur * 0.42
    if t < cut:
        img = a.copy()
    elif t < cut + 0.6:
        img = Image.blend(a, b, (t - cut) / 0.6)
    else:
        img = b.copy()
    d = ImageDraw.Draw(img)
    if t >= cut + 0.6:
        d.rounded_rectangle((8, 280, 330, 480), 14, outline=RED, width=4)
    else:
        d.rounded_rectangle((8, 280, 330, 340), 14, outline=ORANGE, width=4)
    return img


def scene_ci(t, dur, tests):
    img = terminal(t, [(0.3, "blast tests shop/tax.py", tests)])
    tag(ImageDraw.Draw(img), "CI: run only the affected tests")
    return img


def scene_mcp(t, dur, res):
    req = 'tools/call  impact  {"symbol": "tax_for"}'
    body = ["{",
            f'  "symbol": "{res["symbol"]}",',
            '  "affected_functions": [']
    body += [f'    "{r["id"]}",   // {r["dist"]} hop{"s" * (r["dist"] > 1)}' for r in res["affected_functions"]]
    body += ["  ],", '  "tests_to_run": [']
    body += [f'    "{r["id"]}",' for r in res["tests_to_run"]]
    body += ["  ],", f'  "summary": "{res["summary"]}"', "}"]
    img = canvas()
    d = ImageDraw.Draw(img)
    x, y = window(d, "MCP · stdio · blast --db data/shop.rl mcp  (read-only)")
    d.text((x, y), "→ " + req, font=F_MONO_B, fill=GREEN)
    if t > 1.0:
        shown = int((t - 1.0) * 30) + 1
        for i, ln in enumerate((["← result"] + body)[:shown]):
            col = ORANGE if '"summary"' in ln else (MUT if ln.startswith("←") else TXT)
            d.text((x, y + 56 + i * 36), ln, font=F_SMALL if len(ln) > 90 else F_MONO, fill=col)
    tag(d, "Agents: one tool call over MCP", color=GREEN)
    return img


def scene_close(t, dur):
    img = canvas()
    d = ImageDraw.Draw(img)
    title = "Blast Radius"
    w = d.textlength(title, font=F_H1)
    d.text((W / 2 - w / 2, 170), title, font=F_H1, fill=TXT)
    sub = "See what breaks before you change it."
    w = d.textlength(sub, font=F_H2)
    d.text((W / 2 - w / 2, 310), sub, font=F_H2, fill=ORANGE)
    rows = [("Relate", "embedded graph · one .rl file · no server"),
            ("Readers", "CLI · MCP server for agents · CI · interactive map"),
            ("Speed", "pytest's own source (2,200 symbols) indexed in 0.7 s")]
    for i, (k, v) in enumerate(rows):
        if t > 0.6 + i * 0.5:
            d.text((560, 430 + i * 70), k, font=F_TAG, fill=MUT)
            d.text((760, 428 + i * 70), v, font=F_BODY, fill=TXT)
    if t > 2.5:
        url = "github.com/mkchoithani/relate-neo4j-hackathon"
        w = d.textlength(url, font=F_MONO_B)
        d.rounded_rectangle((W / 2 - w / 2 - 30, 680, W / 2 + w / 2 + 30, 750), 16, fill=PANEL, outline=BLUE, width=2)
        d.text((W / 2 - w / 2, 697), url, font=F_MONO_B, fill=TXT)
    return img


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "blast-radius-demo.mp4"))
    args = ap.parse_args()
    for tool in ("ffmpeg", "ffprobe", "say"):
        if not shutil.which(tool):
            sys.exit(f"{tool} not found")
    tmp = tempfile.mkdtemp(prefix="blast-video-")

    impact = shorten(blast("impact", "round_cents").splitlines(), keep=6)
    path = blast("path", "checkout", "round_cents").splitlines()
    tests = blast("tests", "shop/tax.py").splitlines()
    res = mcp_impact("tax_for")
    shots = map_shots(tmp)
    segs = narrate(tmp)

    scenes = {"hook": scene_hook, "impact": lambda t, d: scene_impact(t, d, impact, path),
              "map": lambda t, d: scene_map(t, d, shots), "ci": lambda t, d: scene_ci(t, d, tests),
              "mcp": lambda t, d: scene_mcp(t, d, res), "close": scene_close}
    timeline, t0 = [], 0.0
    for scene, text, dur, aiff in segs:
        length = LEAD + dur + TAIL + (1.5 if scene == "close" else 0)
        timeline.append((t0, length, scene, text, dur, aiff))
        t0 += length
    total = t0
    print(f"video length {total:.1f}s")

    video = os.path.join(tmp, "video.mp4")
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264",
                           "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", video],
                          stdin=subprocess.PIPE)
    for start, length, scene, text, dur, _ in timeline:
        words = text.split()
        for f in range(int(round(length * FPS))):
            t = f / FPS
            img = scenes[scene](t, length)
            # subtitles: reveal the sentence chunk being spoken
            k = (t - LEAD) / dur if dur else 1
            if 0 <= k <= 1.05 or (k > 1 and t < length - 0.3):
                chunks = sentence_chunks(text)
                # time each chunk by its share of the characters
                pos, idx = max(k, 0) * len(text), 0
                acc = 0
                for j, c in enumerate(chunks):
                    acc += len(c) + 1
                    idx = j
                    if pos < acc:
                        break
                subtitle(img, chunks[idx])
            ff.stdin.write(img.tobytes())
    ff.stdin.close()
    ff.wait()

    # narration track: each segment placed at its scene start + LEAD
    inputs, filters = [], []
    for i, (start, _, _, _, _, aiff) in enumerate(timeline):
        inputs += ["-i", aiff]
        ms = int((start + LEAD) * 1000)
        filters.append(f"[{i + 1}:a]adelay={ms}|{ms}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(len(timeline)))
    filters.append(f"{mix}amix=inputs={len(timeline)}:normalize=0,apad[aout]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, *inputs,
                    "-filter_complex", ";".join(filters), "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                    "-movflags", "+faststart", args.out], check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
