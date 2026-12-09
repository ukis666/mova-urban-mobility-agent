"""Build deliverables/presentation/MOVA_Presentation.pptx (3 slides) from facts and real screenshots.

Needs python-pptx (a build-time tool, not a MOVA runtime dependency):
    pip install python-pptx==1.0.2
    python scripts/build_presentation.py
Numbers come from deliverables/testing/TEST_RESULTS.json so the slides match the test report.
"""

from __future__ import annotations

import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
DELIV = ROOT / "deliverables"
OUT = DELIV / "presentation" / "MOVA_Presentation.pptx"
SHOTS = DELIV / "screenshots"
RESULTS = json.loads((DELIV / "testing" / "TEST_RESULTS.json").read_text(encoding="utf-8"))

INK = RGBColor(0x1F, 0x2A, 0x33)      # charcoal (dominant dark)
PAPER = RGBColor(0xFF, 0xFF, 0xFF)
MIST = RGBColor(0xEE, 0xF1, 0xF3)     # light panels
TEAL = RGBColor(0x1F, 0x8A, 0x7E)     # transit green-teal (supporting)
AMBER = RGBColor(0xF2, 0xA5, 0x41)    # signal amber (accent)
MUTED = RGBColor(0x5B, 0x67, 0x70)
HEAD, BODY = "Cambria", "Calibri"


def text(slide, x, y, w, h, runs, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         font=BODY, name=None, space_after=6):
    """runs: str, or list of paragraphs; a paragraph is str or list of (text, {opts})."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, 0)
    paras = runs if isinstance(runs, list) else [runs]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        for chunk in (para if isinstance(para, list) else [(para, {})]):
            t, o = chunk if isinstance(chunk, tuple) else (chunk, {})
            r = p.add_run()
            r.text = t
            r.font.name = o.get("font", font)
            r.font.size = Pt(o.get("size", size))
            r.font.bold = o.get("bold", bold)
            r.font.italic = o.get("italic", False)
            r.font.color.rgb = o.get("color", color)
    return tb


def box(slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, name=None):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        s.name = name
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1.25)
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.12
    return s


def labelled_box(slide, x, y, w, h, title, sub, fill, fg, name):
    s = box(slide, x, y, w, h, fill, name=name)
    tf = s.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    for side in ("margin_left", "margin_right"):
        setattr(tf, side, Inches(0.08))
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = title; r.font.size = Pt(15); r.font.bold = True; r.font.name = BODY; r.font.color.rgb = fg
    if sub:
        p2 = tf.add_paragraph(); p2.alignment = PP_ALIGN.CENTER
        r2 = p2.add_run(); r2.text = sub; r2.font.size = Pt(12); r2.font.name = BODY; r2.font.color.rgb = fg
    return s


def arrow(slide, x1, y1, x2, y2, color=AMBER, both=False):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(2.25)
    ln = c.line._get_or_add_ln()
    from pptx.oxml.ns import qn
    from lxml import etree
    tail = etree.SubElement(ln, qn("a:tailEnd")); tail.set("type", "triangle")
    if both:
        head = etree.SubElement(ln, qn("a:headEnd")); head.set("type", "triangle")
    return c


def title(slide, t, color, sub=None, sub_color=MUTED):
    text(slide, 0.6, 0.38, 12.1, 0.8, t, size=34, color=color, bold=True, font=HEAD, name="Title")
    if sub:
        text(slide, 0.6, 1.12, 12.1, 0.45, sub, size=16, color=sub_color, name="Subtitle")


def footer(slide, n, color):
    text(slide, 0.6, 7.02, 9, 0.3, "MOVA · CSE452 NLP term project · U. Sahin, V. Yilmaz, S. Gurbuz, E. Keven", size=10, color=color, name="Footer")
    text(slide, 12.0, 7.02, 0.75, 0.3, f"{n}/3", size=10, color=color, align=PP_ALIGN.RIGHT, name="Slide number")


def bg(slide, color):
    f = slide.background.fill
    f.solid()
    f.fore_color.rgb = color


def main() -> None:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    reg = RESULTS["real_model"]
    det = RESULTS["deterministic"]

    # ---- Slide 1: problem, MOVA, architecture (dark) -------------------------------------
    s = prs.slides.add_slide(blank)
    bg(s, INK)
    title(s, "MOVA: trip planning through MCP", PAPER,
          "Natural-language trip planning in a simulated city, on a local 4B model", RGBColor(0xC9, 0xD3, 0xDA))
    text(s, 0.6, 1.95, 4.2, 4.6, [
        [("The problem", {"bold": True, "color": AMBER, "size": 18})],
        "Trips trade off time, cost, walking, transfers and reliability, and the best choice changes "
        "with traffic, time of day and disruptions.",
        [("What MOVA does", {"bold": True, "color": AMBER, "size": 18})],
        "Answers English or Turkish requests by discovering MCP tools, choosing and calling them, "
        "and grounding every number in tool results.",
        [("Constraints", {"bold": True, "color": AMBER, "size": 18})],
        "Fully local: Qwen3-4B on a laptop GPU, no cloud API, no keys.",
    ], size=15, color=PAPER, space_after=8, name="Problem text")
    # architecture diagram
    X0 = 5.35
    labelled_box(s, X0, 2.0, 2.3, 1.0, "Dashboard", "map · clock · chat · trace", MIST, INK, "Arch dashboard")
    labelled_box(s, X0 + 3.15, 2.0, 2.3, 1.0, "Agent loop", "bounded, with checks", AMBER, INK, "Arch agent")
    labelled_box(s, X0 + 3.15, 0.0 + 3.85, 2.3, 1.0, "MCP client", "stdio · tools/list", TEAL, PAPER, "Arch client")
    labelled_box(s, X0 + 5.95, 2.0, 1.4, 1.0, "Qwen3-4B", "Ollama · local", MIST, INK, "Arch llm")
    labelled_box(s, X0, 3.85, 2.3, 1.0, "MOVA MCP server", "6 agent tools · 3 resources", TEAL, PAPER, "Arch server")
    labelled_box(s, X0, 5.6, 2.3, 0.95, "Domain engines", "city · traffic · routing · costs", MIST, INK, "Arch domain")
    arrow(s, X0 + 2.3, 2.5, X0 + 3.15, 2.5)
    arrow(s, X0 + 5.45, 2.5, X0 + 5.95, 2.5, both=True)
    arrow(s, X0 + 4.3, 3.0, X0 + 4.3, 3.85)
    arrow(s, X0 + 3.15, 4.35, X0 + 2.3, 4.35, both=True)
    arrow(s, X0 + 1.15, 4.85, X0 + 1.15, 5.6)
    text(s, X0 + 2.35, 4.45, 0.8, 0.3, "JSON-RPC", size=10, color=RGBColor(0xC9, 0xD3, 0xDA), align=PP_ALIGN.CENTER)
    text(s, X0 + 2.55, 5.65, 5.3, 0.9, "The model never calls Python functions: every tool call goes "
         "through the MCP client to the server process. The dashboard uses the same server.",
         size=14, color=PAPER, name="Arch note")
    footer(s, 1, RGBColor(0xC9, 0xD3, 0xDA))
    s.notes_slide.notes_text_frame.text = (
        "About 40 seconds. MOVA plans trips in a fictional city. The point of the project is the agent "
        "architecture: a student MCP server owns the simulated world; the agent discovers its tools at "
        "runtime and the local Qwen3-4B model decides which to call. Everything runs on this laptop.")

    # ---- Slide 2: local LLM, MCP integration, dynamic loop (light) -----------------------
    s = prs.slides.add_slide(blank)
    bg(s, PAPER)
    title(s, "The model picks the tools, the agent checks answers", INK,
          "Qwen3-4B-Instruct-2507 (Q4_K_M) via Ollama, thinking off, context 8192, temperature 0.2")
    steps = [("1  Discover", "tools/list over MCP"), ("2  Decide", "model picks tools + args"),
             ("3  Call via MCP", "structured JSON result"), ("4  Observe", "repeat, at most 6 steps"),
             ("5  Check answer", "numbers + claims vs results")]
    for i, (a, b) in enumerate(steps):
        y = 1.85 + i * 0.98
        labelled_box(s, 0.6, y, 3.1, 0.78, a, b, AMBER if i == 4 else MIST, INK, f"Loop step {i + 1}")
        if i < 4:
            arrow(s, 2.15, y + 0.78, 2.15, y + 0.98, color=TEAL)
    text(s, 4.2, 1.85, 4.0, 0.4, "Different requests, different tools", size=18, bold=True,
         color=TEAL, name="Decisions heading")
    rows = [("“What time is it in the simulation?”", "get_simulation_context"),
            ("“What is a transfer?”", "no tool"),
            ("“2.5 credits, home to university?”", "resolve ×2 → calculate (budget) → Bus 1"),
            ("“Home to the Moon Base?”", "resolve → not_found → explain"),
            ("Bus 1 suspended: “Does my route still work?”", "check_route → blocked → calculate → new plan")]
    for i, (q, t) in enumerate(rows):
        y = 2.4 + i * 0.86
        box(s, 4.2, y, 4.0, 0.74, MIST, name=f"Decision {i + 1}")
        text(s, 4.35, y + 0.06, 3.75, 0.32, q, size=14, bold=True, color=INK)
        text(s, 4.35, y + 0.38, 3.75, 0.32, t, size=13, color=TEAL, font=BODY)
    text(s, 8.75, 1.85, 4.0, 0.4, "Guards for a 4B model", size=18, bold=True, color=TEAL, name="Guards heading")
    text(s, 8.75, 2.4, 4.0, 4.2, [
        [("Unstated arguments removed, ", {"bold": True}), ("stated limits added (also from earlier turns)", {})],
        [("Answer check: ", {"bold": True}), ("every number, clock time and ‘only / fastest / unknown place’ claim must "
                                               "match tool results; one correction, then a verified summary", {})],
        [("Replanning: ", {"bold": True}), ("a blocked route must be followed by a new plan", {})],
        [("Termination: ", {"bold": True}), ("step limit, duplicate-call and unknown-tool guards", {})],
        [("Thinking output ", {"bold": True}), ("is off and never shown, stored or logged", {})],
    ], size=14, color=INK, space_after=10, name="Guards text")
    footer(s, 2, MUTED)
    s.notes_slide.notes_text_frame.text = (
        "About 50 seconds. The loop has no fixed tool order: the model sees the tool schemas from MCP and "
        "chooses. The right column shows real decisions from our tests. Because a 4B model sometimes "
        "invents values, the agent validates arguments and answers but never makes the tool choice itself.")

    # ---- Slide 3: application, evidence, key result --------------------------------------
    s = prs.slides.add_slide(blank)
    bg(s, PAPER)
    title(s, "Live system: replanning after a disruption", INK,
          "Real dashboard, fixed demo seed; every value comes from the MCP server")
    shot = SHOTS / "05_conversation_replanning.png"
    pic = s.shapes.add_picture(str(shot), Inches(0.6), Inches(1.75), width=Inches(6.4))
    pic.name = "Screenshot replanning"
    pic.line.color.rgb = RGBColor(0xC9, 0xD3, 0xDA)
    stats = [(f"{reg['passed']}/{reg['total']}", "real-model scenarios passed\n(all 5 required categories)"),
             (str(det["passed"]), "deterministic tests passed\n(engines, MCP protocol, guards)"),
             (f"{reg['max_single_turn_s']:.0f} s", "slowest single-turn request\n(laptop GPU, local model)"),
             ("72 s", "clean setup from the source ZIP\n(fresh venv, pinned dependencies)")]
    for i, (big, small) in enumerate(stats):
        col, row = i % 2, i // 2
        x, y = 7.35 + col * 2.75, 1.75 + row * 1.75
        box(s, x, y, 2.6, 1.55, MIST, name=f"Stat {i + 1}")
        text(s, x + 0.18, y + 0.12, 2.3, 0.65, big, size=34, bold=True, color=TEAL, font=HEAD)
        text(s, x + 0.18, y + 0.8, 2.3, 0.7, small, size=12, color=INK)
    box(s, 7.35, 5.35, 5.35, 1.45, INK, name="Key result")
    text(s, 7.55, 5.47, 5.0, 1.3, [
        [("Key result", {"bold": True, "color": AMBER, "size": 16})],
        "A route that becomes invalid is detected by a tool result and replaced by a new plan, "
        "without a fixed tool sequence.",
    ], size=14, color=PAPER, space_after=4)
    footer(s, 3, MUTED)
    s.notes_slide.notes_text_frame.text = (
        "About 30 seconds, then switch to the live demo (DEMO_SCRIPT.md). The screenshot is the real "
        "dashboard: after Bus 1 was suspended, check_route reported the route as blocked and the model "
        "calculated a new plan. Numbers on the right come from TEST_RESULTS.json.")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(OUT)
    print(f"saved {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
