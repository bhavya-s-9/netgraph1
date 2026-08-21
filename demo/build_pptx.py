"""Build the Netgraph demo PPTX — 5 slides, Orange corporate palette, business language only."""
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn
from lxml import etree

# ---------- Palette ----------
ORANGE   = RGBColor(0xFF, 0x79, 0x00)
CHAR     = RGBColor(0x11, 0x11, 0x11)
DARK     = RGBColor(0x1A, 0x1A, 0x1A)
BODY     = RGBColor(0x33, 0x33, 0x33)
MUTED    = RGBColor(0x66, 0x66, 0x66)
LIGHT    = RGBColor(0xCC, 0xCC, 0xCC)
FAINT    = RGBColor(0xFA, 0xFA, 0xFA)
CREAM    = RGBColor(0xFF, 0xF2, 0xE6)
WHITE    = RGBColor(0xFF, 0xFF, 0xFF)
EDGE     = RGBColor(0xEE, 0xEE, 0xEE)
FOOT     = RGBColor(0x8A, 0x8A, 0x8A)

FONT_HEAD = "Calibri"       # Acumin Pro not on target machines; Calibri is safe corporate default
FONT_BODY = "Calibri"

# 16:9 at 1920x1080 → use standard widescreen 13.333in x 7.5in
SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

prs = Presentation()
prs.slide_width  = SLIDE_W
prs.slide_height = SLIDE_H
blank = prs.slide_layouts[6]


def add_rect(slide, x, y, w, h, fill, line=None):
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
    shp.fill.solid(); shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
    shp.shadow.inherit = False
    return shp


def add_text(slide, x, y, w, h, text, *,
             font=FONT_BODY, size=18, bold=False, color=BODY,
             align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
             letter_spacing=None, line_spacing=1.2):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.margin_left = tf.margin_right = 0
    tf.margin_top = tf.margin_bottom = 0
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        run = p.add_run()
        run.text = ln
        f = run.font
        f.name = font
        f.size = Pt(size)
        f.bold = bold
        f.color.rgb = color
        if letter_spacing is not None:
            # add rPr spacing
            rPr = run._r.get_or_add_rPr()
            rPr.set("spc", str(letter_spacing))
    return tb


def add_circle(slide, x, y, d, fill, text=None, text_color=WHITE, size=14, bold=True):
    shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, x, y, d, d)
    shp.fill.solid(); shp.fill.fore_color.rgb = fill
    shp.line.fill.background()
    shp.shadow.inherit = False
    if text is not None:
        tf = shp.text_frame
        tf.margin_left = tf.margin_right = 0
        tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run(); r.text = text
        r.font.name = FONT_HEAD; r.font.size = Pt(size); r.font.bold = bold
        r.font.color.rgb = text_color
    return shp


def brand_bar(slide):
    add_rect(slide, Emu(0), Emu(0), Inches(0.08), SLIDE_H, ORANGE)


def footer(slide, page):
    add_text(slide, Inches(0.55), Inches(7.15), Inches(4), Inches(0.3),
             "NETGRAPH", font=FONT_HEAD, size=10, bold=True, color=ORANGE, letter_spacing=200)
    add_text(slide, Inches(11.5), Inches(7.15), Inches(1.5), Inches(0.3),
             f"{page:02d} / 09", font=FONT_BODY, size=10, color=FOOT, align=PP_ALIGN.RIGHT)


def eyebrow(slide, y_in, text):
    add_text(slide, Inches(0.55), Inches(y_in), Inches(10), Inches(0.35),
             text.upper(), font=FONT_HEAD, size=12, bold=True, color=ORANGE, letter_spacing=400)


# ============================================================
# SLIDE 1 — TITLE
# ============================================================
s = prs.slides.add_slide(blank)
add_rect(s, Emu(0), Emu(0), SLIDE_W, SLIDE_H, WHITE)
# soft cream corner
tri = s.shapes.add_shape(MSO_SHAPE.RIGHT_TRIANGLE, Inches(6.5), Inches(3.5), Inches(6.833), Inches(4))
tri.fill.solid(); tri.fill.fore_color.rgb = CREAM
tri.line.fill.background(); tri.shadow.inherit = False
tri.rotation = 180
brand_bar(s)
add_text(s, Inches(0.55), Inches(0.5), Inches(6), Inches(0.35),
         "ORANGE BUSINESS", font=FONT_HEAD, size=13, bold=True, color=ORANGE, letter_spacing=500)
add_text(s, Inches(0.5), Inches(2.0), Inches(12), Inches(2.3),
         "Netgraph.", font=FONT_HEAD, size=140, bold=True, color=CHAR, line_spacing=0.95)
add_text(s, Inches(0.55), Inches(4.4), Inches(11), Inches(1.6),
         "A living, thinking model of our network — so our teams\ncan sell smarter, plan faster, and protect what we've promised.",
         font=FONT_BODY, size=24, color=BODY, line_spacing=1.35)
# orange accent line
add_rect(s, Inches(0.55), Inches(6.05), Inches(0.6), Inches(0.04), ORANGE)
add_text(s, Inches(1.3), Inches(5.9), Inches(10), Inches(0.4),
         "INTERNAL DEMO  ·  EVOLUTION PLATFORM",
         font=FONT_HEAD, size=12, bold=True, color=ORANGE, letter_spacing=400)
footer(s, 1)

# ============================================================
# SLIDE 2 — WHAT IS NETGRAPH + THE IDEA
# ============================================================
s = prs.slides.add_slide(blank)
add_rect(s, Emu(0), Emu(0), SLIDE_W, SLIDE_H, WHITE)
brand_bar(s)
eyebrow(s, 0.5, "What is Netgraph")
add_text(s, Inches(0.55), Inches(1.05), Inches(10), Inches(1.6),
         "A digital twin of our network\nthat thinks for itself.",
         font=FONT_HEAD, size=48, bold=True, color=CHAR, line_spacing=1.05)

body_text = (
    "A perfect virtual copy of every site, every link, and every service we run "
    "for customers — always up to date, always awake.\n\n"
    "Ask it a question in plain language. It reads the live network, does the math, "
    "and answers with the reasoning to back it up.\n\n"
    "One brain that serves sales, planning, and operations — one source of truth "
    "for the whole team."
)
add_text(s, Inches(0.55), Inches(3.2), Inches(7.4), Inches(3.5),
         body_text, font=FONT_BODY, size=16, color=BODY, line_spacing=1.5)

# Right dark visual panel
add_rect(s, Inches(8.4), Inches(1.2), Inches(4.6), Inches(5.4), CHAR)
# outer halo circle
add_circle(s, Inches(9.4), Inches(1.7), Inches(2.6), RGBColor(0x33,0x1a,0x08))
add_circle(s, Inches(10.05), Inches(2.35), Inches(1.3), ORANGE, text="TWIN", text_color=WHITE, size=14, bold=True)
add_text(s, Inches(8.6), Inches(4.6), Inches(4.2), Inches(0.7),
         "One brain, every device.", font=FONT_HEAD, size=22, bold=True,
         color=WHITE, align=PP_ALIGN.CENTER)
add_text(s, Inches(8.7), Inches(5.35), Inches(4.0), Inches(1.1),
         "The twin knows each site, each connection, each customer service — and how they all depend on one another.",
         font=FONT_BODY, size=12, color=LIGHT, align=PP_ALIGN.CENTER, line_spacing=1.4)
footer(s, 2)

# ============================================================
# SLIDE 3 — ARCHITECTURE (v2 business view, with connector names)
# ============================================================
s = prs.slides.add_slide(blank)
add_rect(s, Emu(0), Emu(0), SLIDE_W, SLIDE_H, WHITE)
brand_bar(s)
eyebrow(s, 0.5, "Architecture  ·  the big picture")
add_text(s, Inches(0.55), Inches(1.05), Inches(12), Inches(1.0),
         "Four layers. One conversation.",
         font=FONT_HEAD, size=42, bold=True, color=CHAR, line_spacing=1.05)
add_text(s, Inches(0.55), Inches(2.05), Inches(12), Inches(0.6),
         "Ask a question at the top. The brain in the middle reasons. The twin below stays in sync with the real network.",
         font=FONT_BODY, size=14, color=MUTED, line_spacing=1.4)

# 4 stacked rows, left label (orange), center description, right tag
rows = [
    ("The Conversation", "A plain-English window our teams use to ask, explore, and confirm — no technical language required.", "PEOPLE"),
    ("The Brain",        "Understands the question, decides what to check, does the math, and answers with evidence — never a guess.", "REASONING"),
    ("The Twin",         "The living model of the network — every site, every link, every customer service — kept fresh from the real world.", "LIVING MODEL"),
    ("The World",        "We only read from the systems that already exist. Netgraph never asks another team to change how they work.", "REAL NETWORK"),
]
row_top0 = Inches(2.85); row_h = Inches(0.85); row_gap = Inches(0.12)
for i, (layer, desc, tag) in enumerate(rows):
    y = row_top0 + (row_h + row_gap) * i
    add_rect(s, Inches(0.55), y, Inches(12.4), row_h, FAINT)
    add_rect(s, Inches(0.55), y, Inches(0.08), row_h, ORANGE)
    add_text(s, Inches(0.85), y + Inches(0.2), Inches(2.6), Inches(0.5),
             layer.upper(), font=FONT_HEAD, size=14, bold=True, color=ORANGE, letter_spacing=150)
    add_text(s, Inches(3.6), y + Inches(0.22), Inches(7.5), Inches(0.55),
             desc, font=FONT_BODY, size=13, color=BODY, line_spacing=1.4)
    add_text(s, Inches(11.1), y + Inches(0.28), Inches(1.8), Inches(0.4),
             tag, font=FONT_HEAD, size=10, bold=True, color=MUTED,
             align=PP_ALIGN.RIGHT, letter_spacing=200)

# Guard-rails band
band_top = Inches(6.55)
add_rect(s, Inches(0.55), band_top, Inches(12.4), Inches(0.55), CHAR)
add_text(s, Inches(0.85), band_top + Inches(0.13), Inches(4), Inches(0.4),
         "GUARD-RAILS", font=FONT_HEAD, size=11, bold=True, color=ORANGE, letter_spacing=300)
add_text(s, Inches(3.2), band_top + Inches(0.12), Inches(9.7), Inches(0.4),
         "Every answer carries its reasoning · Every action goes through a human · Every decision is replayable.",
         font=FONT_BODY, size=13, color=WHITE, line_spacing=1.3)
footer(s, 3)

# ============================================================
# SLIDE 4 — KEEPING THE TWIN ALIVE (v2 layout, with connector names)
# ============================================================
s = prs.slides.add_slide(blank)
add_rect(s, Emu(0), Emu(0), SLIDE_W, SLIDE_H, WHITE)
brand_bar(s)
eyebrow(s, 0.5, "Keeping the twin alive")
add_text(s, Inches(0.55), Inches(1.05), Inches(12), Inches(1.0),
         "What we listen to. How the twin stays fresh.",
         font=FONT_HEAD, size=38, bold=True, color=CHAR, line_spacing=1.05)
add_text(s, Inches(0.55), Inches(2.0), Inches(12), Inches(0.55),
         "Netgraph plugs into the systems Orange Business already runs — read-only — and streams what it learns into the twin.",
         font=FONT_BODY, size=14, color=MUTED, line_spacing=1.4)

# ---- Row of source boxes on the LEFT ----
# Each row: name · plain description · connector (where it comes from)
sources = [
    ("Alarms & events",       "What just broke, where, how loud.",                          "from Splunk"),
    ("Network telemetry",     "Live traffic, health, and performance from every device.",   "from Splunk + devices"),
    ("Change & maintenance",  "Planned works, windows, moratoria.",                         "from ServiceNow"),
    ("Customer & service",    "Who buys what, at which sites, under which promise.",        "from BSS + Salesforce"),
    ("Inventory & topology",  "Sites, links, devices, how they connect.",                   "from NSO + vManage"),
]
src_top0 = Inches(2.75); src_h = Inches(0.78); src_gap = Inches(0.1)
src_x = Inches(0.55); src_w = Inches(5.4)

# Column heading
add_text(s, src_x, Inches(2.4), src_w, Inches(0.3),
         "WHERE THE DATA COMES FROM", font=FONT_HEAD, size=11, bold=True,
         color=ORANGE, letter_spacing=250)

for i, (name, desc, source) in enumerate(sources):
    y = src_top0 + (src_h + src_gap) * i
    add_rect(s, src_x, y, src_w, src_h, FAINT)
    add_rect(s, src_x, y, Inches(0.06), src_h, ORANGE)
    add_text(s, src_x + Inches(0.25), y + Inches(0.08), src_w - Inches(0.4), Inches(0.32),
             name, font=FONT_HEAD, size=14, bold=True, color=CHAR)
    add_text(s, src_x + Inches(0.25), y + Inches(0.38), src_w - Inches(0.4), Inches(0.3),
             desc, font=FONT_BODY, size=10.5, color=BODY, line_spacing=1.3)
    # connector line (small, orange, italic-feel via bold color pop)
    add_text(s, src_x + Inches(0.25), y + Inches(0.55), src_w - Inches(0.4), Inches(0.25),
             "→ " + source, font=FONT_HEAD, size=10, bold=True, color=ORANGE, letter_spacing=50)

# ---- Middle arrows ----
mid_x = Inches(6.15); mid_w = Inches(1.4)
for k, y in enumerate([Inches(3.4), Inches(4.3), Inches(5.2)]):
    a = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, mid_x, y, mid_w, Inches(0.5))
    a.fill.solid(); a.fill.fore_color.rgb = ORANGE
    a.line.fill.background(); a.shadow.inherit = False
add_text(s, mid_x, Inches(6.0), mid_w, Inches(0.35),
         "CONTINUOUSLY", font=FONT_HEAD, size=10, bold=True, color=ORANGE,
         align=PP_ALIGN.CENTER, letter_spacing=300)
add_text(s, mid_x, Inches(6.3), mid_w, Inches(0.3),
         "read-only",
         font=FONT_BODY, size=10, color=MUTED, align=PP_ALIGN.CENTER)

# ---- Right side: the twin, and what it does with the data ----
twin_x = Inches(7.8); twin_w = Inches(5.15); twin_top = Inches(2.75)
add_rect(s, twin_x, twin_top, twin_w, Inches(3.75), CHAR)
add_text(s, twin_x + Inches(0.4), twin_top + Inches(0.3), twin_w - Inches(0.8), Inches(0.35),
         "THE LIVING TWIN", font=FONT_HEAD, size=11, bold=True, color=ORANGE, letter_spacing=300)
add_text(s, twin_x + Inches(0.4), twin_top + Inches(0.65), twin_w - Inches(0.8), Inches(0.6),
         "Absorbs the signals and updates itself — non-stop.",
         font=FONT_HEAD, size=18, bold=True, color=WHITE, line_spacing=1.2)

# four mini "what the twin does" tiles inside the dark box
steps = [
    ("SEE",     "Every change on the real network shows up in the twin within seconds."),
    ("LINK",    "Ties each signal to the customers and services it affects."),
    ("REMEMBER","Keeps history so we can replay what happened and why."),
    ("SERVE",   "Ready to answer any question — with the freshest picture."),
]
tile_w = (twin_w - Inches(1.0)) / 2 - Inches(0.1)
tile_h = Inches(1.05)
for i, (t, d) in enumerate(steps):
    col = i % 2; row = i // 2
    tx = twin_x + Inches(0.4) + (tile_w + Inches(0.2)) * col
    ty = twin_top + Inches(1.5) + (tile_h + Inches(0.15)) * row
    add_rect(s, tx, ty, tile_w, tile_h, DARK)
    add_rect(s, tx, ty, Inches(0.05), tile_h, ORANGE)
    add_text(s, tx + Inches(0.2), ty + Inches(0.12), tile_w - Inches(0.3), Inches(0.3),
             t, font=FONT_HEAD, size=12, bold=True, color=ORANGE, letter_spacing=250)
    add_text(s, tx + Inches(0.2), ty + Inches(0.42), tile_w - Inches(0.3), Inches(0.6),
             d, font=FONT_BODY, size=11, color=LIGHT, line_spacing=1.4)

# ---- Bottom band: promise ----
band_top = Inches(6.7)
add_rect(s, Inches(0.55), band_top, Inches(12.4), Inches(0.4), CREAM)
add_rect(s, Inches(0.55), band_top, Inches(0.06), Inches(0.4), ORANGE)
add_text(s, Inches(0.85), band_top + Inches(0.07), Inches(12), Inches(0.35),
         "We only read. We change nothing. Existing teams keep working the way they always have.",
         font=FONT_HEAD, size=13, bold=True, color=CHAR)

footer(s, 4)

# ============================================================
# SLIDE 5 — HOW IT WORKS + AUTONOMY
# ============================================================
s = prs.slides.add_slide(blank)
add_rect(s, Emu(0), Emu(0), SLIDE_W, SLIDE_H, WHITE)
brand_bar(s)
eyebrow(s, 0.5, "How it works")
add_text(s, Inches(0.55), Inches(1.05), Inches(12), Inches(1.5),
         "The twin takes each device\nunder its wing — on its own.",
         font=FONT_HEAD, size=44, bold=True, color=CHAR, line_spacing=1.05)
add_text(s, Inches(0.55), Inches(2.9), Inches(12), Inches(0.9),
         "No manual set-up per site. The twin discovers, understands, and follows every device across the network by itself — and grows as the network grows.",
         font=FONT_BODY, size=15, color=MUTED, line_spacing=1.4)

# Four steps
steps = [
    ("1", "Discovers",   "Finds every site and connection on its own — no lists to maintain by hand."),
    ("2", "Understands", "Figures out what each device does, who it serves, and how it depends on the others."),
    ("3", "Watches",     "Follows the live behaviour of every device continuously — traffic, health, changes."),
    ("4", "Reasons",     "Answers questions about any device, any customer, any moment — with evidence."),
]
col_w = Inches(2.9); gap = Inches(0.2); left0 = Inches(0.55); top = Inches(4.1); box_h = Inches(2.2)
for i, (n, t, d) in enumerate(steps):
    x = left0 + (col_w + gap) * i
    add_rect(s, x, top, col_w, box_h, FAINT)
    add_circle(s, x + Inches(0.25), top + Inches(0.25), Inches(0.55), ORANGE,
               text=n, size=16, bold=True)
    add_text(s, x + Inches(0.25), top + Inches(1.0), col_w - Inches(0.5), Inches(0.4),
             t, font=FONT_HEAD, size=18, bold=True, color=CHAR)
    add_text(s, x + Inches(0.25), top + Inches(1.45), col_w - Inches(0.5), Inches(0.7),
             d, font=FONT_BODY, size=11, color=BODY, line_spacing=1.4)

# Highlight note
add_rect(s, Inches(0.55), Inches(6.55), Inches(12.4), Inches(0.55), CREAM)
add_rect(s, Inches(0.55), Inches(6.55), Inches(0.06), Inches(0.55), ORANGE)
add_text(s, Inches(0.85), Inches(6.6), Inches(12), Inches(0.5),
         "The important part: the twin adopts new devices automatically. When the network grows, the twin grows with it — nobody has to teach it.",
         font=FONT_BODY, size=13, color=CHAR, line_spacing=1.4)
footer(s, 5)

# ============================================================
# SLIDE 4 — THREE JOBS
# ============================================================
s = prs.slides.add_slide(blank)
add_rect(s, Emu(0), Emu(0), SLIDE_W, SLIDE_H, WHITE)
brand_bar(s)
eyebrow(s, 0.5, "What Netgraph does")
add_text(s, Inches(0.55), Inches(1.05), Inches(12), Inches(1.0),
         "Three jobs, one platform.",
         font=FONT_HEAD, size=44, bold=True, color=CHAR, line_spacing=1.05)
add_text(s, Inches(0.55), Inches(2.15), Inches(12), Inches(0.7),
         "The same brain serves the whole customer lifecycle — before the sale, during planning, after something breaks.",
         font=FONT_BODY, size=15, color=MUTED, line_spacing=1.4)

cards = [
    ("Before the sale", "Can we sell this?",
     "“A retail chain wants secure links to 200 stores by December.”",
     "Netgraph reads the ask in plain language, checks the network, and answers in minutes: yes, no, or yes if we relax one thing — with the reasoning.",
     "Faster, more confident quotes."),
    ("Planning ahead", "What if we do X?",
     "“If I win this deal, where does the network hurt? What should I upgrade next?”",
     "Netgraph simulates the change against the twin, shows the impact, and suggests the smallest investment that unlocks the most revenue.",
     "Smarter capacity decisions."),
    ("After the break", "Something's broken. Now what?",
     "“An alarm just fired. Which customers are hurting? What's the safest fix?”",
     "Netgraph identifies the affected customers, ranks recovery options, and hands the engineer a ready-to-approve action plan.",
     "Contain problems before customers feel them."),
]
c_w = Inches(4.0); c_gap = Inches(0.15); c_left0 = Inches(0.55); c_top = Inches(3.05); c_h = Inches(3.8)
for i, (step, title, q, body, val) in enumerate(cards):
    x = c_left0 + (c_w + c_gap) * i
    # card background
    add_rect(s, x, c_top, c_w, c_h, WHITE, line=EDGE)
    # top orange stripe
    add_rect(s, x, c_top, c_w, Inches(0.1), ORANGE)
    # content
    inner_x = x + Inches(0.35); inner_w = c_w - Inches(0.7)
    add_text(s, inner_x, c_top + Inches(0.35), inner_w, Inches(0.3),
             step.upper(), font=FONT_HEAD, size=11, bold=True, color=ORANGE, letter_spacing=300)
    add_text(s, inner_x, c_top + Inches(0.7), inner_w, Inches(0.7),
             title, font=FONT_HEAD, size=22, bold=True, color=CHAR, line_spacing=1.1)
    add_text(s, inner_x, c_top + Inches(1.45), inner_w, Inches(0.7),
             q, font=FONT_BODY, size=12, color=MUTED, line_spacing=1.4)
    q_run = None  # italic set below via alt path
    add_text(s, inner_x, c_top + Inches(2.25), inner_w, Inches(1.15),
             body, font=FONT_BODY, size=12, color=BODY, line_spacing=1.45)
    # value bottom bar
    add_rect(s, inner_x, c_top + c_h - Inches(0.55), inner_w, Inches(0.02), ORANGE)
    add_text(s, inner_x, c_top + c_h - Inches(0.45), inner_w, Inches(0.4),
             val, font=FONT_HEAD, size=12, bold=True, color=CHAR)

footer(s, 6)

# ============================================================
# SLIDE 7 — PRE-SALES FLOW (customer walks in → answer out)
# ============================================================
s = prs.slides.add_slide(blank)
add_rect(s, Emu(0), Emu(0), SLIDE_W, SLIDE_H, WHITE)
brand_bar(s)
eyebrow(s, 0.5, "Pre-sales in action  ·  a walk-through")
add_text(s, Inches(0.55), Inches(1.05), Inches(12), Inches(1.0),
         "From customer ask to feasible quote — in minutes.",
         font=FONT_HEAD, size=36, bold=True, color=CHAR, line_spacing=1.05)
add_text(s, Inches(0.55), Inches(2.0), Inches(12), Inches(0.55),
         "A retail customer walks in wanting secure links to 200 stores by December. Here's what happens next.",
         font=FONT_BODY, size=13, color=MUTED, line_spacing=1.4)

# ---- Six horizontal steps with connecting arrows ----
flow = [
    ("1", "Customer asks",
     "Sales rep types the ask in plain English into Netgraph — no technical form."),
    ("2", "Netgraph reads",
     "It understands intent: sites, service type, dates, quality of service, jurisdictions."),
    ("3", "Twin checks",
     "It looks at the live network — capacity, coverage, spare bandwidth, maintenance windows."),
    ("4", "Brain computes",
     "It runs the math on feasibility, cost, and risk against real constraints."),
    ("5", "Answer + reasoning",
     "Verdict: feasible / infeasible / feasible if we relax one thing — with proof."),
    ("6", "Quote goes out",
     "Sales rep pushes a confident, defensible proposal to the customer the same day."),
]

n = len(flow)
step_w = Inches(1.85)
step_gap = Inches(0.15)
step_top = Inches(2.9)
step_h = Inches(2.65)
row_left0 = Inches(0.55)

# card rectangles + arrows between them
for i, (num, title, desc) in enumerate(flow):
    x = row_left0 + (step_w + step_gap) * i
    # card
    add_rect(s, x, step_top, step_w, step_h, FAINT)
    add_rect(s, x, step_top, step_w, Inches(0.06), ORANGE)
    # number circle
    add_circle(s, x + Inches(0.2), step_top + Inches(0.25), Inches(0.5), ORANGE,
               text=num, size=15, bold=True)
    # title
    add_text(s, x + Inches(0.15), step_top + Inches(0.9), step_w - Inches(0.3), Inches(0.5),
             title, font=FONT_HEAD, size=13, bold=True, color=CHAR, line_spacing=1.15)
    # description
    add_text(s, x + Inches(0.15), step_top + Inches(1.4), step_w - Inches(0.3), Inches(1.15),
             desc, font=FONT_BODY, size=9.5, color=BODY, line_spacing=1.4)
    # arrow (skip after last card)
    if i < n - 1:
        ax = x + step_w + Inches(0.005)
        aw = step_gap - Inches(0.01)
        ay = step_top + step_h/2 - Inches(0.18)
        a = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, ax, ay, aw, Inches(0.36))
        a.fill.solid(); a.fill.fore_color.rgb = ORANGE
        a.line.fill.background(); a.shadow.inherit = False

# ---- Below: what the customer actually says + what comes out ----
lane_top = Inches(5.85)
lane_h = Inches(0.9)
lane_w = (Inches(12.4) - Inches(0.3)) / 2

# LEFT lane: customer ask
add_rect(s, Inches(0.55), lane_top, lane_w, lane_h, CREAM)
add_rect(s, Inches(0.55), lane_top, Inches(0.06), lane_h, ORANGE)
add_text(s, Inches(0.85), lane_top + Inches(0.1), lane_w - Inches(0.4), Inches(0.3),
         "CUSTOMER ASK (in plain English)",
         font=FONT_HEAD, size=10, bold=True, color=ORANGE, letter_spacing=250)
add_text(s, Inches(0.85), lane_top + Inches(0.38), lane_w - Inches(0.4), Inches(0.5),
         "“We need secure links to 200 retail stores by December, plus a backup path at every site.”",
         font=FONT_BODY, size=12, color=CHAR, line_spacing=1.35)

# RIGHT lane: Netgraph answer
right_x = Inches(0.55) + lane_w + Inches(0.3)
add_rect(s, right_x, lane_top, lane_w, lane_h, CHAR)
add_rect(s, right_x, lane_top, Inches(0.06), lane_h, ORANGE)
add_text(s, right_x + Inches(0.3), lane_top + Inches(0.1), lane_w - Inches(0.4), Inches(0.3),
         "NETGRAPH ANSWER (with reasoning)",
         font=FONT_HEAD, size=10, bold=True, color=ORANGE, letter_spacing=250)
add_text(s, right_x + Inches(0.3), lane_top + Inches(0.38), lane_w - Inches(0.4), Inches(0.5),
         "Feasible for 187 sites now. 13 sites need a carrier swap — 6-week lead. Alternative: fibre for 10, wireless backup for 3.",
         font=FONT_BODY, size=12, color=WHITE, line_spacing=1.35)

# ---- Bottom band ----
band_top = Inches(6.95)
add_rect(s, Inches(0.55), band_top, Inches(12.4), Inches(0.3), ORANGE)
add_text(s, Inches(0.85), band_top + Inches(0.02), Inches(12), Inches(0.26),
         "Same brain, same twin — Post-sales mitigation follows the same six-step pattern.",
         font=FONT_HEAD, size=12, bold=True, color=WHITE, letter_spacing=100)

footer(s, 7)

# ============================================================
# SLIDE 8 — FUTURE SCOPE (where agentic capabilities plug in)
# ============================================================
s = prs.slides.add_slide(blank)
add_rect(s, Emu(0), Emu(0), SLIDE_W, SLIDE_H, WHITE)
brand_bar(s)
eyebrow(s, 0.5, "Future scope  ·  the agentic road ahead")
add_text(s, Inches(0.55), Inches(1.05), Inches(12), Inches(1.0),
         "Start with answers. Grow into actions.",
         font=FONT_HEAD, size=38, bold=True, color=CHAR, line_spacing=1.05)
add_text(s, Inches(0.55), Inches(2.0), Inches(12), Inches(0.55),
         "Today Netgraph advises. Tomorrow, with the right guard-rails, agents can take safe steps on the network on their own — always with a human in the loop.",
         font=FONT_BODY, size=13, color=MUTED, line_spacing=1.4)

# ---- Maturity ladder: 3 horizons ----
# Horizon columns side-by-side, each with a status badge
horizons = [
    {
        "badge": "TODAY",
        "badge_fill": ORANGE,
        "title": "Advisory",
        "sub": "Answers · reasoning · runbooks",
        "items": [
            ("Pre-sales feasibility",  "Plain-English ask → feasible verdict + reasoning."),
            ("What-if & planning",     "Impact simulation + upgrade recommendations."),
            ("Post-sales mitigation",  "Ranked fix options + ready-to-approve runbook."),
        ],
    },
    {
        "badge": "NEXT",
        "badge_fill": CHAR,
        "title": "Guided action",
        "sub": "Human clicks → agent executes",
        "items": [
            ("Auto-drafted changes",   "Agent writes the change request; human approves."),
            ("Push via existing tools","Executes through NSO / vManage — the same channel humans use."),
            ("Verify + roll back",     "Health probes confirm recovery; rolls back on failure."),
        ],
    },
    {
        "badge": "LATER",
        "badge_fill": DARK,
        "title": "Autonomous agents",
        "sub": "Bounded self-driving inside guard-rails",
        "items": [
            ("Self-healing mitigations", "Agents fix low-risk faults autonomously, log everything."),
            ("Continuous re-planning",   "Twin proposes upgrades as demand shifts, no prompt needed."),
            ("Multi-agent orchestration","Feasibility, planning, and mitigation agents collaborate."),
        ],
    },
]

col_w = (Inches(12.4) - Inches(0.4)) / 3
col_top = Inches(2.75)
col_h = Inches(4.05)
col_gap = Inches(0.2)

for i, H in enumerate(horizons):
    x = Inches(0.55) + (col_w + col_gap) * i
    # card
    add_rect(s, x, col_top, col_w, col_h, FAINT)
    add_rect(s, x, col_top, col_w, Inches(0.08), ORANGE)
    # badge
    add_rect(s, x + Inches(0.3), col_top + Inches(0.3), Inches(1.1), Inches(0.35), H["badge_fill"])
    add_text(s, x + Inches(0.3), col_top + Inches(0.35), Inches(1.1), Inches(0.3),
             H["badge"], font=FONT_HEAD, size=11, bold=True, color=WHITE,
             align=PP_ALIGN.CENTER, letter_spacing=200)
    # title
    add_text(s, x + Inches(0.3), col_top + Inches(0.85), col_w - Inches(0.6), Inches(0.5),
             H["title"], font=FONT_HEAD, size=22, bold=True, color=CHAR, line_spacing=1.1)
    # sub
    add_text(s, x + Inches(0.3), col_top + Inches(1.35), col_w - Inches(0.6), Inches(0.3),
             H["sub"], font=FONT_BODY, size=11, color=MUTED)
    # items list
    item_y0 = col_top + Inches(1.8)
    for j, (t, d) in enumerate(H["items"]):
        y = item_y0 + Inches(0.72) * j
        # small orange dot
        dot = s.shapes.add_shape(MSO_SHAPE.OVAL, x + Inches(0.3), y + Inches(0.1), Inches(0.14), Inches(0.14))
        dot.fill.solid(); dot.fill.fore_color.rgb = ORANGE
        dot.line.fill.background(); dot.shadow.inherit = False
        add_text(s, x + Inches(0.55), y, col_w - Inches(0.85), Inches(0.3),
                 t, font=FONT_HEAD, size=12, bold=True, color=CHAR)
        add_text(s, x + Inches(0.55), y + Inches(0.28), col_w - Inches(0.85), Inches(0.45),
                 d, font=FONT_BODY, size=10, color=BODY, line_spacing=1.4)

# ---- Arrow spanning the three columns ----
arrow_y = col_top + col_h + Inches(0.15)
arrow_x = Inches(0.55)
arrow_w = Inches(12.4)
a = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, arrow_x, arrow_y, arrow_w, Inches(0.32))
a.fill.solid(); a.fill.fore_color.rgb = ORANGE
a.line.fill.background(); a.shadow.inherit = False
add_text(s, arrow_x, arrow_y + Inches(0.05), arrow_w, Inches(0.24),
         "MORE AUTONOMY   ·   MORE GUARD-RAILS   ·   ALWAYS AUDITABLE",
         font=FONT_HEAD, size=11, bold=True, color=WHITE,
         align=PP_ALIGN.CENTER, letter_spacing=300)

footer(s, 8)

# ============================================================
# SLIDE 9 — BUSINESS VALUE
# ============================================================
s = prs.slides.add_slide(blank)
add_rect(s, Emu(0), Emu(0), SLIDE_W, SLIDE_H, WHITE)
brand_bar(s)
eyebrow(s, 0.5, "What we want to achieve  ·  Business value")
add_text(s, Inches(0.55), Inches(1.05), Inches(12), Inches(1.5),
         "Turn hours into minutes.\nTurn opinion into evidence.",
         font=FONT_HEAD, size=44, bold=True, color=CHAR, line_spacing=1.05)
add_text(s, Inches(0.55), Inches(2.85), Inches(12), Inches(0.5),
         "Four places Netgraph moves the numbers that matter to the business.",
         font=FONT_BODY, size=15, color=MUTED)

metrics = [
    ("↑", "Revenue capture",         "Win more deals by answering feasibility faster, and by offering options where today we say no."),
    ("↓", "Service credits & churn", "Fewer service-level breaches, fewer credits paid, more customers renewing."),
    ("↓", "Time spent per question", "Days of investigation collapse into minutes of guided conversation."),
    ("↑", "Return on network spend", "Upgrade decisions grounded in evidence — invest where the money is, not where the noise is."),
]
m_w = Inches(2.98); m_gap = Inches(0.15); m_left0 = Inches(0.55); m_top = Inches(3.55); m_h = Inches(2.3)
for i, (k, t, d) in enumerate(metrics):
    x = m_left0 + (m_w + m_gap) * i
    add_rect(s, x, m_top, m_w, m_h, CHAR)
    inner_x = x + Inches(0.3); inner_w = m_w - Inches(0.6)
    add_text(s, inner_x, m_top + Inches(0.2), inner_w, Inches(0.9),
             k, font=FONT_HEAD, size=56, bold=True, color=ORANGE, line_spacing=1.0)
    add_text(s, inner_x, m_top + Inches(1.05), inner_w, Inches(0.55),
             t, font=FONT_HEAD, size=15, bold=True, color=WHITE, line_spacing=1.2)
    add_text(s, inner_x, m_top + Inches(1.55), inner_w, Inches(0.75),
             d, font=FONT_BODY, size=10, color=LIGHT, line_spacing=1.4)

# Orange band
band_top = Inches(6.15)
add_rect(s, Inches(0.55), band_top, Inches(12.4), Inches(0.7), ORANGE)
add_text(s, Inches(0.85), band_top + Inches(0.13), Inches(2.5), Inches(0.5),
         "BOTTOM LINE", font=FONT_HEAD, size=12, bold=True, color=WHITE, letter_spacing=400)
add_text(s, Inches(3.6), band_top + Inches(0.12), Inches(9.2), Inches(0.55),
         "Faster answers, safer decisions, happier customers — from the same network we already run.",
         font=FONT_HEAD, size=15, bold=True, color=WHITE, line_spacing=1.3)

footer(s, 9)

import os
base = r"c:\Users\ZDYP1335\OneDrive - orange.com\Bureau\Netgraph\demo\Netgraph_Demo"
saved = False
for suffix in ["", "_v2", "_v3", "_v4", "_v5"]:
    candidate = f"{base}{suffix}.pptx"
    try:
        prs.save(candidate)
        print("Saved:", candidate)
        saved = True
        break
    except PermissionError:
        continue
if not saved:
    raise RuntimeError("All target filenames locked — close PowerPoint and retry.")
