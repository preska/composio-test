"""Draws docs/architecture.svg, the as-is solution architecture of this repository, and
deploy/agentcore/architecture.svg, how the same process is hosted on AWS.

Run: python scripts/draw_architecture.py

Style: icons with short labels, grey panels for groups, a dashed boundary around the
helpdesk process, external systems on the right, grouped by role, numbered steps. Every component and
arrow traces to code; the component table in docs/architecture.md gives the details.
Icon colours: blue application, purple LLM and agent, orange integration, green data,
red runtime control, grey external. Brand logos mark third-party systems.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brand_icons import BRANDS

W, H = 1750, 910
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
INK, MUTED, SOFT, BG, LINE, PANEL = "#1F2937", "#6B7280", "#4B5563", "#FFFFFF", "#9CA3AF", "#F3F4F6"
BLUE, PURPLE, ORANGE, GREEN, RED, GREY = "#2563EB", "#7C3AED", "#EA580C", "#16A34A", "#DC2626", "#6B7280"
CP_DARK = "#0F0F0F"  # composio.dev
TOKEN = "#0284C7"  # OAuth token flows
STEP = "#15803D"
o: list[str] = []
a = o.append


def esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "&#8217;")


def text(x, y, t, size=13, weight=400, fill=INK, anchor="middle"):
    a(f'<text xml:space="preserve" x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
      f'fill="{fill}" text-anchor="{anchor}">{esc(t)}</text>')


# ------------------------------------------------------------------ icons (centred on cx, cy; ~40px)
def i_person(cx, cy, c):
    a(f'<circle cx="{cx}" cy="{cy - 12}" r="10" fill="{c}"/>'
      f'<path d="M{cx - 20},{cy + 22} a20,18 0 0 1 40,0 z" fill="{c}"/>')




def i_terminal(cx, cy, c):
    a(f'<rect x="{cx - 20}" y="{cy - 16}" width="40" height="32" rx="5" fill="{c}"/>'
      f'<path d="M{cx - 12},{cy - 6} l7,6 l-7,6" fill="none" stroke="#fff" stroke-width="2.6"/>'
      f'<path d="M{cx - 1},{cy + 7} h11" stroke="#fff" stroke-width="2.6"/>')


def i_app(cx, cy, c):
    for dx in (-10, 10):
        for dy in (-10, 10):
            a(f'<rect x="{cx + dx - 8}" y="{cy + dy - 8}" width="16" height="16" rx="3" fill="{c}"/>')


def i_agent(cx, cy, c):
    a(f'<circle cx="{cx}" cy="{cy}" r="21" fill="{c}"/>'
      f'<path d="M{cx + 10},{cy - 6} a11,11 0 1 0 1,9" fill="none" stroke="#fff" stroke-width="3"/>'
      f'<path d="M{cx + 5},{cy - 9} l6,3 l1,-7" fill="none" stroke="#fff" stroke-width="3"/>')


def i_shield(cx, cy, c):
    a(f'<path d="M{cx},{cy - 18} l15,6 v9 c0,10 -7,17 -15,21 c-8,-4 -15,-11 -15,-21 v-9 z" fill="{c}"/>')


def i_funnel(cx, cy, c):
    a(f'<path d="M{cx - 17},{cy - 15} h34 l-12,15 v14 l-10,5 v-19 z" fill="{c}"/>')


def i_chip(cx, cy, c):
    a(f'<rect x="{cx - 13}" y="{cy - 13}" width="26" height="26" rx="4" fill="{c}"/>')
    for k in (-7, 0, 7):
        a(f'<path d="M{cx + k},{cy - 19} v5 M{cx + k},{cy + 14} v5 M{cx - 19},{cy + k} h5 M{cx + 14},{cy + k} h5" '
          f'stroke="{c}" stroke-width="2.4"/>')


def i_check(cx, cy, c):
    a(f'<circle cx="{cx}" cy="{cy}" r="17" fill="{c}"/>'
      f'<path d="M{cx - 8},{cy} l6,6 l10,-12" fill="none" stroke="#fff" stroke-width="3"/>')


def i_plug(cx, cy, c):
    a(f'<rect x="{cx - 13}" y="{cy - 6}" width="26" height="18" rx="5" fill="{c}"/>'
      f'<path d="M{cx - 6},{cy - 6} v-10 M{cx + 6},{cy - 6} v-10 M{cx},{cy + 12} v8" stroke="{c}" stroke-width="3.4"/>')


def i_approve(cx, cy, c):
    i_person(cx - 4, cy, c)
    a(f'<circle cx="{cx + 13}" cy="{cy + 10}" r="9" fill="#fff" stroke="{c}" stroke-width="2"/>'
      f'<path d="M{cx + 8},{cy + 10} l4,4 l6,-7" fill="none" stroke="{c}" stroke-width="2.2"/>')




def brand(name, size=40):
    """A brand mark centred on (cx, cy), in its own colour."""
    vb, colour, d = BRANDS[name]

    def draw(cx, cy, *_):
        k = size / vb
        a(f'<path transform="translate({cx - size / 2},{cy - size / 2}) scale({k})" fill="{colour}" d="{d}"/>')
    return draw


def i_composio(cx, cy, *_):
    a(f'<rect x="{cx - 22}" y="{cy - 22}" width="44" height="44" rx="10" fill="{CP_DARK}" stroke="#2A2A2A"/>')
    brand("composio", 30)(cx, cy)




def i_link(cx, cy, c):
    a(f'<rect x="{cx - 17}" y="{cy - 7}" width="20" height="14" rx="7" fill="none" stroke="{c}" stroke-width="3"/>'
      f'<rect x="{cx - 3}" y="{cy - 7}" width="20" height="14" rx="7" fill="none" stroke="{c}" stroke-width="3"/>')


def i_key(cx, cy, c):
    a(f'<circle cx="{cx - 6}" cy="{cy}" r="7" fill="none" stroke="{c}" stroke-width="3"/>'
      f'<path d="M{cx + 1},{cy} h14 M{cx + 11},{cy} v6 M{cx + 15},{cy} v5" stroke="{c}" stroke-width="3"/>')


def i_session(cx, cy, c):
    a(f'<rect x="{cx - 16}" y="{cy - 13}" width="32" height="26" rx="4" fill="none" stroke="{c}" stroke-width="3"/>'
      f'<path d="M{cx - 9},{cy - 3} h18 M{cx - 9},{cy + 5} h11" stroke="{c}" stroke-width="2.6"/>')


def i_window(cx, cy, c):
    a(f'<rect x="{cx - 20}" y="{cy - 17}" width="40" height="34" rx="4" fill="{c}"/>'
      f'<rect x="{cx - 16}" y="{cy - 7}" width="32" height="20" rx="2" fill="#fff"/>'
      f'<circle cx="{cx - 14}" cy="{cy - 12}" r="1.8" fill="#fff"/><circle cx="{cx - 8}" cy="{cy - 12}" r="1.8" fill="#fff"/>'
      f'<path d="M{cx - 11},{cy - 1} h22 M{cx - 11},{cy + 6} h14" stroke="{c}" stroke-width="2.4"/>')


def i_flow(cx, cy, c):
    a(f'<rect x="{cx - 20}" y="{cy - 17}" width="14" height="12" rx="2" fill="{c}"/>'
      f'<rect x="{cx - 7}" y="{cy - 6}" width="14" height="12" rx="2" fill="{c}"/>'
      f'<rect x="{cx + 6}" y="{cy + 5}" width="14" height="12" rx="2" fill="{c}"/>'
      f'<path d="M{cx - 13},{cy - 5} v5 h6 M{cx},{cy + 6} v5 h6" fill="none" stroke="{c}" stroke-width="2"/>')






def i_cloud(cx, cy, c):
    a(f'<path d="M{cx - 14},{cy + 13} a10,10 0 0 1 -1,-20 a14,14 0 0 1 26,-3 a11,11 0 0 1 4,23 z" fill="{c}"/>')


def i_gate(cx, cy, c):
    a(f'<rect x="{cx - 19}" y="{cy - 17}" width="38" height="34" rx="5" fill="{c}"/>'
      f'<path d="M{cx - 11},{cy} h20 M{cx + 3},{cy - 7} l7,7 l-7,7" fill="none" stroke="#fff" stroke-width="3"/>')


def i_function(cx, cy, c):
    a(f'<rect x="{cx - 19}" y="{cy - 19}" width="38" height="38" rx="6" fill="{c}"/>'
      f'<path d="M{cx - 8},{cy - 10} h4 l11,20 h3 M{cx - 1},{cy - 2} l-7,12" fill="none" stroke="#fff" stroke-width="3"/>')


def i_queue(cx, cy, c):
    for k in (-16, -4, 8):
        a(f'<rect x="{cx + k}" y="{cy - 14}" width="9" height="28" rx="2" fill="{c}"/>')


def i_docs(cx, cy, c):
    a(f'<rect x="{cx - 10}" y="{cy - 19}" width="26" height="32" rx="3" fill="{c}" opacity="0.5"/>'
      f'<rect x="{cx - 16}" y="{cy - 13}" width="26" height="32" rx="3" fill="{c}"/>')
    for k in (-4, 3, 10):
        a(f'<path d="M{cx - 11},{cy + k} h16" stroke="#fff" stroke-width="2"/>')


def node(cx, cy, icon, name, ref="", *args):
    """An icon with its name and code reference underneath."""
    icon(cx, cy, *args)
    text(cx, cy + 42, name, 13.5, 700)
    if ref:
        text(cx, cy + 59, ref, 11.5, 500, MUTED)


def row(x, y, w, icon, color, name, ref):
    """A component inside the gateway: icon on the left, name and reference on the right."""
    a(f'<rect x="{x}" y="{y - 27}" width="{w}" height="54" rx="8" fill="#fff" stroke="#E5E7EB"/>')
    icon(x + 30, y, color)
    text(x + 60, y - 3, name, 13.5, 700, INK, "start")
    text(x + 60, y + 15, ref, 11.5, 500, MUTED, "start")


def panel(x, y, w, h, title):
    a(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{PANEL}"/>')
    text(x + w / 2, y + 26, title, 13.5, 600, INK)


def arrow(d, label=None, at=None, color=INK, dash=False, both=False, anchor="middle", dot=False):
    st = ' stroke-dasharray="6 4"' if dash else ""
    if dot:
        st = ' stroke-dasharray="2 4" stroke-linecap="round"'
    s = ' marker-start="url(#ah)"' if both and color == INK else (f' marker-start="url(#ah{color[1:]})"' if both else "")
    e = ' marker-end="url(#ah)"' if color == INK else f' marker-end="url(#ah{color[1:]})"'
    a(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.6"{st}{s}{e}/>')
    if label:
        text(at[0], at[1], label, 12, 500, SOFT if color == INK else color, anchor)


def badge(cx, cy, n):
    a(f'<circle cx="{cx}" cy="{cy}" r="13" fill="{STEP}"/>')
    text(cx, cy + 5, str(n), 13.5, 700, "#fff")


def begin():
    a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">')
    a('<defs>')
    for mid, c in (("ah", INK), (f"ah{GREEN[1:]}", GREEN), (f"ah{GREY[1:]}", GREY), (f"ah{TOKEN[1:]}", TOKEN)):
        a(f'<marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
          f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>')
    a(f'</defs><rect width="{W}" height="{H}" fill="{BG}"/>')


begin()

# ------------------------------------------------------------------ the helpdesk process
a(f'<rect x="180" y="70" width="980" height="780" rx="6" fill="none" stroke="{LINE}" stroke-width="1.2" stroke-dasharray="8 6"/>')
text(200, 90, "Helpdesk · src/helpdesk/ · one Python process, on your machine or on Amazon Bedrock AgentCore", 12.5, 500, MUTED, "start")

PT, PB = 100, 650  # panel top and bottom
panel(210, PT, 170, PB - PT, "Channel")
panel(410, PT, 170, PB - PT, "Application")
panel(610, PT, 170, PB - PT, "Agent")
panel(810, PT, 320, PB - PT, "Gateway")
a(f'<rect x="810" y="690" width="150" height="130" fill="{PANEL}"/>')

Y1, Y2, Y3, Y4, Y5, Y6 = 190, 270, 350, 430, 510, 590  # gateway rows
YU = 220  # first user-facing row
GX, GW_ = 828, 274
GR = GX + GW_  # gateway rows' right edge
GUT_L, GUT_R = 600, GR + 14  # routing gutters left of the agent column and right of the gateway rows

node(295, YU, brand("slack", 36), "Slack adapter", "adapters/slack.py")
node(495, YU, i_window, "Helpdesk", "pipeline.py", BLUE)
node(495, Y5, i_terminal, "CLI", "__main__.py", BLUE)
AX, AW = 625, 140  # agent card spans the model, tool and answer rows
a(f'<rect x="{AX}" y="{Y2 - 27}" width="{AW}" height="{Y4 - Y2 + 54}" rx="8" fill="#fff" stroke="#E5E7EB"/>')
node(695, Y3 - 22, i_agent, "Agent", "agent.py", PURPLE)
node(695, Y5, i_flow, "Deterministic workflows", "workflows/ · address.py", BLUE)

row(GX, Y1, GW_, i_funnel, RED, "Intake", "screen.py · policy.py")
row(GX, Y2, GW_, i_chip, PURPLE, "Model client ◐", "llm.py")
row(GX, Y3, GW_, i_shield, RED, "Tool authorization", "policy.py · access.py")
row(GX, Y4, GW_, i_check, RED, "Result check", "checks.py")
row(GX, Y5, GW_, i_plug, ORANGE, "Tool execution", "tools.py · access.py")
row(GX, Y6, GW_, i_approve, RED, "Human approval", "approvals.py")

node(885, 755, i_docs, "Sample data", "roster, policies", GREEN)

# ------------------------------------------------------------------ users
node(90, YU, i_person, "Employee", "Slack", GREY)
node(90, Y6, i_person, "Approver", "Slack", GREY)

# ------------------------------------------------------------------ external systems
def group(x, y, w, h, title):
    a(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="none" stroke="{LINE}" stroke-width="1.2"/>')
    text(x + w / 2, y + 23, title, 13.5, 600, INK)


group(1225, 106, 495, 134, "Model provider")
node(1350, 164, brand("claude", 34), "Claude API", "claude-haiku-5-5")
node(1594, 164, i_cloud, "Amazon Bedrock", "anthropic.claude-haiku-5-5", ORANGE)
# Enterprise AI integration platform: Composio and the parts of it this repo uses
# (gateway/access.py ComposioExecutor; README "Connect the live accounts").
CPX, CPY, CPW, CPH = 1225, 284, 270, 366
RX, RW = CPX + 15, CPW - 30
group(CPX, CPY, CPW, CPH, "Enterprise AI integration platform")
# Composio is the box: its logo and name head it, and the rows below are its parts.
i_composio(RX + 22, Y3 - 4)
text(RX + 56, Y3 - 7, "Composio", 15, 700, INK, "start")
text(RX + 56, Y3 + 11, "acts as the user", 11.5, 500, MUTED, "start")
a(f'<path d="M{RX},{Y3 + 30} H{RX + RW}" stroke="#E5E7EB" stroke-width="1.2"/>')
row(RX, Y4, RW, i_link, GREY, "Connect Link", "one sign-in per connection")
row(RX, Y5, RW, i_session, GREY, "Session", "user_id · one tool · one ca_…")
row(RX, Y6, RW, i_key, TOKEN, "Connected account", "ca_… · access + refresh token")
APX = 1540  # enterprise applications
group(APX, CPY, 180, CPH, "Enterprise applications")
node(APX + 90, 400, brand("googlesheets", 38), "Google Sheets", "System of record · HR")
node(APX + 90, 560, brand("github", 38), "GitHub", "Ticketing")

group(1225, 690, 495, 130, "Database")
node(1350, 748, brand("postgresql", 36), "PostgreSQL", "store.py · db.py")
for k, (name, what) in enumerate((("helpdesk", "requests, approvals, paused runs"), ("audit", "tool calls, events · append-only"),
                                  ("cache", "model responses"))):
    text(1452, 742 + 24 * k, name, 12.5, 700, INK, "start")
    text(1520, 742 + 24 * k, what, 11.5, 500, MUTED, "start")


def dot(x, y, c=INK):
    a(f'<circle cx="{x}" cy="{y}" r="3.2" fill="{c}"/>')


# ------------------------------------------------------------------ messages (orthogonal)
G = 24  # clearance between an icon's centre and an arrow end
LB = YU + 70  # just below the Slack adapter's label
# employee and approver use Slack; the adapter turns events into calls
arrow(f"M{90 + G},{YU} H{295 - G - 4}", "message", (192, YU - 8), both=True, dash=True)
arrow(f"M{90 + G},{Y6} H283 V{LB}", "card / click", (192, Y6 - 8), both=True, dash=True)
arrow(f"M{295 + G + 4},{YU} H{495 - G}", "handle() · resume()", (397, YU - 8), both=True)
arrow(f"M495,{Y5 - G} V{YU + 68}", "handle() · resume()", (482, 410), anchor="end")
# approvals.decide(): from the adapter's buttons and the CLI's approve / reject
arrow(f"M307,{LB} V{Y6} H{GX - 2}", "decide()", (350, Y6 - 8), both=True)
a(f'<path d="M495,{Y5 + 72} V{Y6}" stroke="{INK}" stroke-width="1.6"/>')
dot(495, Y6)
# helpdesk opens the gateway, then runs the agent on the session it returns
arrow(f"M495,{YU - G} V150 H{GX + 140} V{Y1 - 29}", "gw.open()", (503, 176), anchor="start")
arrow(f"M{495 + G},{YU} H{GUT_L - 6} a6,6 0 0 1 12,0 H695 V{Y2 - 29}", None)
text(557, YU - 8, "run()", 12, 500, SOFT)
# intake routes: a workflow, or human approval (the agent route returns to the helpdesk)
arrow(f"M{GX - 2},{Y1} H{GUT_L} V{Y5} H{695 - G - 2}", "route", (720, Y1 - 8))
a(f'<path d="M{GUT_L},{Y5} V{Y6}" stroke="{INK}" stroke-width="1.6"/>')
dot(GUT_L, Y5)
dot(GUT_L, Y6)
arrow(f"M{GR - 40},{Y1 + 27} V{Y2 - 29}", "classify", (GR - 48, Y1 + 44), anchor="end")
# the agent loop: every model call, tool call and answer passes through the gateway
arrow(f"M{AX + AW + 2},{Y2} H{GX - 2}", "model", (796, Y2 - 8), both=True)
arrow(f"M{AX + AW + 2},{Y3} H{GX - 2}", "tool", (796, Y3 - 8), both=True)
arrow(f"M{AX + AW + 2},{Y4} H{GX - 2}", "answer", (796, Y4 - 8), both=True)
arrow(f"M{695 + G},{Y5} H{GX - 2}", "calls", (796, Y5 - 8))
arrow(f"M{GR + 2},{Y3 + 10} H{GUT_R} V{Y5 - 12} H{GR + 2}", None)
arrow(f"M{GR - 40},{Y6 - 27} V{Y5 + 29}", "approved calls", (GR - 48, Y5 + 44), anchor="end")
# external systems
arrow(f"M{GR + 2},{Y2} H1472 V{240 + 2}", "Messages API · API key, sign-in or IAM", (1300, Y2 - 8), both=True)
arrow(f"M{GR + 2},{Y5} H{RX - 2}", "execute()", (1196, Y5 - 8), both=True)
# OAuth: each user signs in through a Connect Link, once per connection; Composio keeps the tokens on the
# connected account, and each session uses its account's token to call the API
RE = RX + RW  # right edge of the Composio rows
arrow(f"M{RE + 2},{Y4} H{CPX + CPW + 12} V{Y3} H{APX - 2}", None, color=GREY, dot=True)
arrow(f"M{APX - 2},{Y6} H{RE + 2}", None, color=TOKEN, dot=True)
arrow(f"M{RE - 40},{Y6 - 27} V{Y5 + 29}", None, color=TOKEN, dot=True)
JX = CPX + CPW + 28  # where the session's calls branch to the two applications
arrow(f"M{RE + 2},{Y5} H{JX} V400 H{APX + 90 - G}", None, color=TOKEN, dot=True)
arrow(f"M{JX},{Y5} V560 H{APX + 90 - G}", None, color=TOKEN, dot=True)
dot(JX, Y5, TOKEN)
# data
arrow(f"M1060,{PB} V755 H1223", "reads and writes", (1052, 680), color=GREEN, anchor="end")
a(f'<path d="M545,{PB} V836 H1060 V755" fill="none" stroke="{GREEN}" stroke-width="1.6"/>')
text(555, 700, "writes", 12, 500, GREEN, "start")
dot(1060, 755, GREEN)
arrow(f"M885,{755 - G} V{PB}", "reads", (895, 680), color=GREEN, anchor="start")

# how the helpdesk signs in to each service (docs/architecture.md, Trust boundaries)
text(187, YU + 17, "bot token + app token", 11, 500, MUTED)
text(187, YU + 31, "or signing secret", 11, 500, MUTED)
text(1194, Y5 + 17, "API key", 11, 500, MUTED)
text(1110, 747, "password or IAM", 11, 500, MUTED)

# ------------------------------------------------------------------ steps
badge(60, YU - 48, 1)
badge(GX, Y1 - 27, 2)
badge(AX, Y2 - 27, 3)
badge(CPX, CPY, 4)
badge(60, Y6 - 48, 5)

# ------------------------------------------------------------------ legend
LY = 884
CW = 6.6  # approximate width of one 12px character
entries = [("sq", c, t) for c, t in ((BLUE, "Application"), (PURPLE, "LLM and agent"), (ORANGE, "Integration"),
                                     (GREEN, "Data"), (RED, "Runtime control"), (GREY, "External"))]
entries += [("call", None, "call"), ("both", None, "request and response"), ("dash", None, "Slack event"), ("oauth", None, "OAuth sign-in"), ("token", None, "OAuth token"),
            ("none", None, "◐ partially implemented")]
widths = [(0 if k == "none" else 22 if k == "sq" else 42) + len(t) * CW for k, _, t in entries]
GAP = 22
x = W / 2 - (sum(widths) + GAP * (len(entries) - 1)) / 2
for (k, c, t), w in zip(entries, widths):
    if k == "sq":
        a(f'<rect x="{x}" y="{LY - 11}" width="14" height="14" rx="3" fill="{c}"/>')
        text(x + 22, LY + 1, t, 12, 500, SOFT, "start")
    elif k == "none":
        text(x, LY + 1, t, 12, 500, SOFT, "start")
    else:
        colour = {"oauth": GREY, "token": TOKEN}.get(k, INK)
        arrow(f"M{x},{LY - 4} H{x + 34}", color=colour, both=(k == "both"), dash=(k == "dash"),
              dot=k in ("oauth", "token"))
        text(x + 42, LY + 1, t, 12, 500, SOFT, "start")
    x += w + GAP

a("</svg>")
(Path(__file__).resolve().parent.parent / "docs/architecture.svg").write_text("\n".join(o))


# ================================================================== hosted on AWS
# Every box is a resource in deploy/agentcore/template.yaml or a service it calls.
o.clear()
W, H = 1440, 640
begin()
YM = 250  # the row a Slack request travels along
a(f'<rect x="190" y="50" width="1000" height="530" rx="6" fill="none" stroke="{LINE}" stroke-width="1.2" stroke-dasharray="8 6"/>')
text(210, 568, "Your AWS account · deploy/agentcore/template.yaml · runtime and database in private subnets, outbound through a NAT gateway", 12.5, 500, MUTED, "start")
panel(220, 120, 200, 240, "Public endpoint")
panel(440, 120, 300, 240, "Relay")
panel(770, 120, 390, 240, "AgentCore Runtime")
panel(220, 400, 520, 140, "Secrets Manager")
panel(770, 400, 390, 140, "Storage")

node(90, YM, brand("slack", 38), "Slack", "HTTP events")
node(270, YM, i_gate, "API Gateway", "HTTPS", BLUE)
node(375, YM, i_function, "receive", "Lambda", BLUE)
node(520, YM, i_queue, "SQS queue", "FIFO, one at a time", ORANGE)
node(670, YM, i_function, "deliver", "Lambda", BLUE)
RTX = 790
a(f'<rect x="{RTX}" y="160" width="350" height="180" rx="8" fill="#fff" stroke="#E5E7EB"/>')
text(RTX + 14, 182, "one session = one microVM = one process", 11.5, 500, MUTED, "start")
node(875, YM, i_shield, "AgentCore adapter", "adapters/agentcore.py", RED)
node(1060, YM, i_window, "Slack adapter, helpdesk", "same code as local", BLUE)
node(375, 465, i_key, "Signing secret", "Slack only", TOKEN)
node(610, 465, i_key, "Settings", "Slack bot and Composio keys", TOKEN)
node(880, 465, i_queue, "Dead-letter queue", "failed requests, 14 days", ORANGE)
node(1060, 465, brand("postgresql", 36), "RDS for PostgreSQL", "private; audit log, approvals")

group(1235, 120, 180, 160, "Model")
node(1325, 190, i_cloud, "Amazon Bedrock", "Claude Haiku 5.5", ORANGE)
group(1235, 320, 180, 160, "Tools (live only)")
i_composio(1325, 390)
text(1325, 432, "Composio", 13.5, 700)
text(1325, 449, "Google Sheets, GitHub", 11.5, 500, MUTED)

arrow(f"M{90 + 26},{YM} H{270 - 23}", "event / click", (160, YM - 10), dash=True)
arrow(f"M{270 + 22},{YM} H{375 - 23}")
arrow(f"M{375 + 22},{YM} H{520 - 21}", "enqueue", (459, YM - 10))
arrow(f"M{520 + 21},{YM} H{670 - 23}", "in order", (595, YM - 10))
arrow(f"M{670 + 22},{YM} H{875 - 20}", "invoke", (740, YM - 10))
arrow(f"M{875 + 20},{YM} H{1060 - 24}", "dispatch", (965, YM - 10))
arrow(f"M1060,{YM - 22} V84 H90 V{YM - 26}", "replies and approval cards · Slack Web API", (575, 76))
arrow(f"M375,{465 - 14} V{YM + 68}", "reads", (383, 382), color=TOKEN, anchor="start")
arrow(f"M{610 + 26},465 H755 V318 H{RTX - 2}", "reads both", (695, 457), color=TOKEN)
arrow(f"M1060,{YM + 68} V{465 - 23}", "IAM sign-in, TLS", (1068, 382), color=GREEN, both=True, anchor="start")
arrow(f"M520,{YM + 68} V380 H880 V{465 - 18}", None)
text(865, 374, "after 5 failed tries", 12, 500, SOFT, "end")
arrow(f"M{1060 + 24},{YM - 6} H1212 V190 H{1325 - 26}", None, both=True)
arrow(f"M{1060 + 24},{YM + 6} H1212 V390 H{1325 - 26}", None, both=True)

badge(60, YM - 46, 1)
badge(348, YM - 46, 2)
badge(643, YM - 46, 3)
badge(848, YM - 46, 4)
badge(1033, YM - 46, 5)

x = 330
for k, c, t in (("dash", INK, "Slack event"), ("call", INK, "call"), ("both", INK, "request and response"),
                ("call", TOKEN, "secret"), ("call", GREEN, "data")):
    arrow(f"M{x},{H - 24} H{x + 34}", color=c, both=(k == "both"), dash=(k == "dash"))
    text(x + 42, H - 19, t, 12, 500, SOFT, "start")
    x += 42 + len(t) * CW + 34
a("</svg>")
(Path(__file__).resolve().parent.parent / "deploy/agentcore/architecture.svg").write_text("\n".join(o))
