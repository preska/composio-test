"""Draws architecture.svg. Run: python scripts/draw_architecture.py"""
W, H = 1640, 960
TOP = 96  # crop: no title or caption
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, monospace"
INK, MUTED, SOFT, LINE, BG = "#0F172A", "#64748B", "#475569", "#CBD5E1", "#F8FAFC"
CORE, CORE_D, CORE_L = "#2563EB", "#1E3A8A", "#EFF6FF"      # core application (blue)
GW = "#1E293B"                                               # gateway, enforcement point (navy fill)
CMP, CMP_L = "#7C3AED", "#F5F3FF"                            # Composio, external integration (purple)
DATA, DATA_L = "#047857", "#ECFDF5"                          # data store (green)
ASYNC = "#C2410C"                                            # asynchronous (orange, dashed)
EXT, EXT_L = "#64748B", "#FFFFFF"                            # external systems and actors (grey)
o = []
a = o.append


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "&#8217;")


def text(x, y, t, size=13, weight=400, fill=INK, anchor="start", mono=False, ls=None):
    f = f' font-family="{MONO}"' if mono else ""
    s = f' letter-spacing="{ls}"' if ls else ""
    a(f'<text xml:space="preserve" x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{f}{s}>{esc(t)}</text>')


def lines(x, y, ts, size=12.5, fill=SOFT, gap=18, **k):
    for i, t in enumerate(ts):
        text(x, y + i * gap, t, size, fill=fill, **k)


def rect(x, y, w, h, fill="#FFFFFF", stroke=LINE, r=10, sw=1.2, dash=None, shadow=True):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    f = ' filter="url(#sh)"' if shadow else ""
    a(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}{f}/>')


def wire(d, kind="sync"):
    col, dash, m = {"sync": (INK, "", "mInk"), "async": (ASYNC, ' stroke-dasharray="7 5"', "mAsync"),
                    "log": (DATA, ' stroke-dasharray="2 4"', "mData"), "ext": (CMP, "", "mCmp")}[kind]
    a(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="1.8" stroke-linejoin="round"{dash} marker-end="url(#{m})"/>')


def badge(x, y, n):
    a(f'<circle cx="{x}" cy="{y}" r="11" fill="{CORE}"/>')
    text(x, y + 4.5, str(n), 12.5, 700, "#FFFFFF", "middle")


def card(x, y, w, h, title, sub=None, body=(), kind="core", tag=None):
    fill, stroke, tfill, sfill, bfill = {
        "core": ("#FFFFFF", CORE, INK, CORE, SOFT),
        "gw": (GW, GW, "#FFFFFF", "#93C5FD", "#CBD5E1"),
        "data": (DATA_L, DATA, INK, DATA, SOFT),
        "ext": (EXT_L, EXT, INK, MUTED, SOFT),
        "cmp": (CMP_L, CMP, INK, CMP, SOFT)}[kind]
    rect(x, y, w, h, fill, stroke, sw=1.5)
    mono = title.startswith(("workflow:", "agent", "human_review"))
    text(x + 18, y + 28, title, 14.5 if mono else 15.5, 700, tfill, mono=mono)
    if tag:
        text(x + w - 18, y + 28, tag, 12, 600, sfill, "end")
    yy = y + 28
    if sub:
        text(x + 18, y + 47, sub, 12, 500, sfill, mono=sub.startswith(("helpdesk", "data/", "qwen")))
        yy = y + 47
    lines(x + 18, yy + 22, body, 12.5, bfill)


a(f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H - TOP}" viewBox="0 {TOP} {W} {H - TOP}" font-family="{FONT}">
<defs>
  <filter id="sh" x="-5%" y="-5%" width="110%" height="120%"><feDropShadow dx="0" dy="1.5" stdDeviation="3" flood-color="#0F172A" flood-opacity="0.07"/></filter>
''')
for mid, col in [("mInk", INK), ("mAsync", ASYNC), ("mData", DATA), ("mCmp", CMP)]:
    a(f'  <marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{col}"/></marker>')
a(f'</defs>\n<rect y="{TOP}" width="{W}" height="{H - TOP}" fill="{BG}"/>')

# ---------------------------------------------------------------- zones
# helpdesk service boundary (internal)
rect(256, 104, 896, 676, fill="#FFFFFF", stroke=LINE, r=14, sw=1.2, shadow=False)
text(276, 128, "HELPDESK SERVICE · one Python process", 11.5, 700, MUTED, ls=1.2)
text(40, 128, "SLACK", 11.5, 700, MUTED, ls=1.2)
text(1196, 128, "EXTERNAL INTEGRATION", 11.5, 700, CMP, ls=1.2)
text(1460, 128, "PROVIDER APIS", 11.5, 700, MUTED, ls=1.2)

# ---------------------------------------------------------------- Slack actors
card(40, 300, 186, 150, "Employee", "Slack · #ask-hr-it",
     ["Slack user mapped to", "employee ID by the", "Bolt adapter (Socket", "Mode, outbound only)"], "ext")
badge(214, 300, 1)
card(40, 610, 186, 140, "Approver", "Slack · #hr-approvals",
     ["Head of People or IT", "Manager; only the named", "approver's click counts"], "ext")

# ---------------------------------------------------------------- gateway + store
card(296, 300, 236, 170, "Gateway", "helpdesk/gateway/",
     ["Roster lookup: who is asking", "Classify: rules + local model", "Route, in code (policy.route)", "Check every tool call"], "gw")
badge(520, 300, 2)
card(296, 520, 236, 104, "Audit log", "SQLite · data/*.db, owner-only",
     ["route, every call with user_id", "and Composio log ID, approvals"], "data")
wire("M414,470 V518", "log")
text(424, 500, "every step", 12, 500, DATA)

# employee <-> gateway (two parallel, opposite)
wire("M226,350 H294")
text(260, 342, "request", 12, 500, MUTED, "middle")
wire("M296,420 H228")
text(260, 440, "reply", 12, 500, MUTED, "middle")
badge(260, 460, 5)

# ---------------------------------------------------------------- routing trunk
text(604, 150, "ROUTES (one per request)", 11.5, 700, MUTED, ls=1.2)
badge(588, 146, 3)
wire("M532,385 H598")
wire("M566,385 V215 H598")
wire("M566,385 V660 H598")

# ---------------------------------------------------------------- route: workflow
card(600, 165, 530, 100, "workflow:address_change", None,
     ["Both classifiers say address_change. Calls chosen by code:",
      "VALUES_GET → VALUES_UPDATE (address cell), then a ticket."], tag="no model")

# ---------------------------------------------------------------- route: agent loop
rect(600, 290, 530, 280, fill=CORE_L, stroke=CORE, sw=1.5)
text(618, 318, "agent", 14.5, 700, mono=True)
text(668, 318, "loop · max 4 model turns · 3 tools, none writes a record", 12, 500, CORE)
card(618, 336, 180, 76, "Model call", "local model (Ollama)", ["qwen3-8b, 3 tool schemas"])
card(872, 336, 186, 76, "Gateway check", None, ["allowed? under budget?", "identity × tool × target"], "gw")
wire("M798,374 H870")
text(835, 366, "tool call", 12, 500, MUTED, "middle")
# result back
wire("M1194,470 H708 V414")
text(865, 462, "result → next model turn", 12, 600, INK, "middle")
text(865, 488, "a refused call never reaches Composio; the model gets an error", 12, 400, MUTED, "middle")
card(618, 504, 494, 50, "Final JSON {status, reply}", None, [])
text(1094, 532, "checked; a false claim → People team", 12, 500, SOFT, "end")

# ---------------------------------------------------------------- route: human review
card(600, 610, 530, 140, "human_review", None,
     ["Sensitive, or sender unverified. No model before the decision.",
      "Approve: the listed calls run as the approver (→ Composio),",
      "then the agent words the reply. Reject: nothing runs."], tag="needs approval")
# approver <-> review (async), under the audit box, no crossings
wire("M600,700 H228", "async")
text(414, 692, "approval card", 12, 500, ASYNC, "middle")
wire("M228,730 H598", "async")
text(414, 750, "approve / reject", 12, 500, ASYNC, "middle")

# ---------------------------------------------------------------- Composio
CX, CW = 1196, 220
rect(CX, 165, CW, 585, CMP_L, CMP, sw=1.8)
a(f'<path d="M{CX},{165+10} a10,10 0 0 1 10,-10 h{CW-20} a10,10 0 0 1 10,10 v36 h-{CW} z" fill="{CMP}"/>')
text(CX + 18, 190, "Composio", 17, 700, "#FFFFFF")
badge(CX + CW - 22, 186, 4)
text(CX + 18, 236, "session.execute()", 12.5, 600, CMP, mono=True)
for i, (t, d) in enumerate([
        ("Session per user_id", ["the acting employee,", "approver or ticket_bot"]),
        ("One tool enabled", ["any other tool refused"]),
        ("Their connected account", ["auth config sets the", "OAuth scope"]),
        ("Token injected server-side", ["never reaches the helpdesk"]),
        ("Returns result + log ID", [])]):
    y = 274 + i * 94
    text(CX + 18, y, t, 13.5, 700)
    lines(CX + 18, y + 19, d, 12.3, SOFT, 17)
# route -> Composio
wire("M1130,215 H1194")
wire("M1058,374 H1194")
text(1100, 366, "execute", 12, 500, MUTED, "middle")
wire("M1130,680 H1194")

# ---------------------------------------------------------------- providers
card(1460, 255, 156, 110, "Google Sheets", None, ["HR records; each", "sheet shared only", "with its employee"], "ext")
card(1460, 470, 156, 92, "GitHub", None, ["IT and People", "tickets"], "ext")
wire("M1416,310 H1458", "ext")
wire("M1416,516 H1458", "ext")
text(1438, 300, "OAuth", 11.5, 600, CMP, "middle")
text(1438, 506, "OAuth", 11.5, 600, CMP, "middle")

# ---------------------------------------------------------------- legend
rect(40, 812, W - 80, 118, "#FFFFFF", LINE, r=12, shadow=False)
text(60, 840, "LEGEND", 11.5, 700, MUTED, ls=1.2)
sw = [("#FFFFFF", CORE, "Helpdesk component"), (GW, GW, "Gateway (enforcement point)"), (DATA_L, DATA, "Data store"),
      (CMP_L, CMP, "Composio"), (EXT_L, EXT, "Slack user or external API")]
for i, (f, s, t) in enumerate(sw):
    x = 60 + i * 230
    a(f'<rect x="{x}" y="856" width="26" height="18" rx="4" fill="{f}" stroke="{s}" stroke-width="1.5"/>')
    text(x + 36, 870, t, 12.5, fill=SOFT)
for i, (k, t) in enumerate([("sync", "call (returns a result)"), ("async", "approval, asynchronous"),
                            ("log", "writes to the audit log"), ("ext", "provider API call with injected token")]):
    x = 60 + i * 300
    wire(f"M{x},904 H{x+40}", k)
    text(x + 52, 908, t, 12.5, fill=SOFT)
badge(1290, 904, 1)
text(1308, 908, "steps match the README flow", 12.5, fill=SOFT)

a("</svg>")
open(__import__("pathlib").Path(__file__).resolve().parent.parent / "architecture.svg", "w").write("\n".join(o))
