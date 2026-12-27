"""Draws docs/security-architecture.svg: the production security architecture in SECURITY.md.

Run: python scripts/draw_security_architecture.py

This is a target design, not the as-is system (that is docs/architecture.svg). Layout
follows the Azure Architecture Center style: a dashed boundary per trust zone, grey panels
for groups, labelled icons and numbered steps. Components carry only a name; SECURITY.md describes them.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diagram_style import (
    BOX,
    IDENT,
    INK,
    MUTED,
    ZONE,
    agent,
    approve,
    badge,
    begin,
    box,
    branch,
    brand,
    chart,
    composio,
    database,
    dot,
    flask,
    gauge,
    guard,
    identity,
    key,
    label,
    ledger,
    line,
    lock,
    monitor,
    node,
    panel,
    people,
    person,
    save,
    server,
    shield,
    small,
    steps,
    text,
    ticket,
    verdict,
)

W, H = 1608, 1000
begin(W, H, top=22)

Y1, Y2, Y3 = 165, 390, 540  # rows: model calls and replies; requests and tool calls; workflows and approvals
UX, AX, XT = 95, 405, 512  # people; application; shared route for tool calls
IN, RUN = 266, 566  # guardrails: requests and replies; calls to models and tools
S1, S2, S3 = 698, 853, 1008  # tool gateway
CX, BX, XR = 1243, 1388, 1356  # Composio; business systems and the route to them
LANE = 630  # identity and approvals
BOTTOM = 672  # the upper half ends
AUDIT, PLAT = 760, 866  # audit trail; platform services

# ---------------------------------------------------------------- boundaries
box(205, 36, 901, 684, "none", ZONE, 1.4, "8 5")
text(221, 707, "Your cloud", 15, 500, MUTED, "start")
panel(320, 76, 170, BOTTOM - 76, "Application")
box(327, 112, 156, 230, "#fff", "#D1D5DB")
box(610, 76, 484, BOTTOM - 76, "#E6F1FB", "#0F62AE", 1.8)
text(852, 103, "Security and governance layer", 18, 700)
box(628, 120, 448, 90, "#fff", "#C7DCEF")
box(628, 244, 448, 412, "#fff", "#C7DCEF")
text(852, 274, "Tool gateway", 16, 600)
box(1168, 62, 400, 148, "#fff", BOX, 1.4, "7 4")
text(1368, 90, "Model set", 16, 600)
box(1168, 244, 150, BOTTOM - 244, "#E6F1FB", "#0F62AE", 1.8)

# ---------------------------------------------------------------- components
node(UX, Y2, person, "Employee")
node(UX, 514, identity, "Identity provider")
node(UX, LANE - 6, person, "Approver")

for y, name in ((118, "HR Agent"), (193, "IT Agent"), (268, "General Agent")):
    box(333, y, 144, 68, "#fff", "#7C5CD6", 1.4)
    small(agent, 0.55)(352, y + 37)
    text(371, y + 40, name, 15, 500, INK, "start")
node(AX, Y2, branch, "Intake and routing")
node(AX, Y3, steps, "Fixed workflows")

shield(766, Y1)
text(804, Y1 + 6, "LLM gateway", 16.5, 500, INK, "start")
node(S1, Y2, person, "Verified identity")
node(S2, Y2, verdict, "Authorization")
node(S3, Y2, gauge, "Limits and", "timeouts")
node(S2, Y3, approve, "Human approval")

for x, mark, name in ((1216, "claude", "Claude"), (1292, "openai", "GPT"), (1368, "gemini", "Gemini"), (1444, "meta", "Llama"), (1520, "mistral", "Mistral")):
    brand(mark, x, 142, 40)
    text(x, 192, name, 15.5, 500)

composio(1184, 256)
node(CX, Y2, person, "User session")
node(CX, 500, server, "Tool execution")
node(CX, 606, key, "OAuth tokens")

text(BX + 90, 235, "Business systems", 16, 600)
for k, (icon, name) in enumerate(((people, "HR system"), (ticket, "IT service desk"), (lock, "Access management"), (database, "Data sources"))):
    box(BX, 246 + 109 * k, 180, 99, "#fff", BOX)
    node(BX + 90, 284 + 109 * k, small(icon, 0.9), name)

box(40, AUDIT, 1528, 86, "#F3F4F6", "#334155", 1.6)
small(ledger, 0.95)(80, AUDIT + 43)
text(114, AUDIT + 38, "End-to-end", 16.5, 600, INK, "start")
text(114, AUDIT + 59, "audit trail", 16.5, 600, INK, "start")
for k, name in enumerate(("Request", "Routing", "Model call", "Authorization", "Approval", "Tool call", "Result")):
    x = 244 + 156 * k
    box(x, AUDIT + 24, 122, 38, "#fff", "#CBD5E1")
    text(x + 61, AUDIT + 49, name, 15.5, 500)
    if k:
        line(f"M{x - 33},{AUDIT + 43} H{x - 2}")
small(monitor, 0.95)(1450, AUDIT + 44)
text(1488, AUDIT + 50, "SIEM", 16.5, 600, INK, "start")

panel(40, PLAT, 1528, 76, "")
text(62, PLAT + 44, "Platform services", 16, 600, INK, "start")
for x, icon, name in ((360, database, "Database"), (640, key, "Secrets manager"), (960, chart, "Monitoring and alerts"), (1280, flask, "Model evaluation")):
    small(icon, 0.9)(x, PLAT + 38)
    text(x + 36, PLAT + 44, name, 16.5, 500, INK, "start")

# guardrails: gates on the flows
guard(IN, Y1 - 30, Y1 + 38, "Output")
guard(IN, Y2 - 46, Y2 + 46, "Input")
guard(RUN, Y1 - 30, Y2 + 46, "Runtime")

# ---------------------------------------------------------------- flows
# request in, reply out, and model calls
line(f"M{UX + 36},{Y2} H{AX - 34}")
label(166, Y2 - 12, "request")
line(f"M317,{Y1} H{UX} V{Y2 - 32}")
label(152, Y1 - 12, "reply")
line(f"M{AX},{Y2 - 26} V345")
line(f"M{AX},{Y2 + 62} V{Y3 - 30}")
line(f"M493,{Y1} H625", both=True)
label(524, Y1 + 24, "model", "calls")
line(f"M1079,{Y1} H1165", both=True)

# tool calls: identity, authorization, approval when sensitive, then Composio
line(f"M486,300 H{XT} V{Y3} H{AX + 34}", both=True)
line(f"M{XT},{Y2} H{S1 - 32}")
dot(XT, Y2)
label(XT + 7, Y2 - 30, "tool", "calls", anchor="start")
line(f"M{S1 + 32},{Y2} H{S2 - 36}")
line(f"M{S2 + 40},{Y2} H{S3 - 32}")
line(f"M{S2},{Y2 + 62} V{Y3 - 32}", both=True)
label(S2 + 12, Y2 + 98, "sensitive calls", anchor="start")
line(f"M{S3 + 34},{Y2} H{CX - 32}", both=True)
line(f"M{CX},{Y2 + 60} V473")
line(f"M{CX},577 V561")
line(f"M{CX + 32},513 H{XR}", both=True, end=False)
line(f"M{BX - 3},295 H{XR} V622 H{BX - 3}", both=True)
line(f"M{XR},404 H{BX - 3}")
line(f"M{XR},513 H{BX - 3}")
for y in (404, 513):
    dot(XR, y)

# sign-in, identity and approvals: never through the agent
line(f"M{UX},{Y2 + 62} V482", "ident")
label(UX + 10, 472, "sign in", anchor="start", fill=IDENT)
line(f"M{UX + 34},514 H178 V{LANE}", "ident", end=False)
line(f"M{UX + 34},{LANE} H{S2} V{Y3 + 62}", "ident", both=True)
line(f"M{S1},{LANE} V{Y2 + 62}", "ident")
for x in (178, S1):
    dot(x, LANE, IDENT)
label(AX, LANE + 21, "identity and approvals", fill=IDENT)

# audit trail
for x, y in ((655, 723), (CX, BOTTOM + 3)):  # everything in your cloud, and Composio
    line(f"M{x},{y} V{AUDIT - 3}", "logs")
line(f"M1305,{AUDIT + 43} H1418", "logs")
# ---------------------------------------------------------------- steps
for x, y, n in ((UX - 48, Y2 - 26, 1), (AX - 54, Y2 - 30, 2), (327, 112, 3), (628, 120, 4), (628, 244, 5),
                (S2 - 48, Y3 - 22, 6), (1168, 244, 7), (BX, 246, 8), (IN - 34, Y1 - 93, 9), (40, AUDIT, 10), (40, PLAT, 11)):
    badge(x, y, n)

# ---------------------------------------------------------------- legend
for x, kind, t in ((450, "sync", "requests and data"), (690, "ident", "identity and approvals"), (970, "logs", "audit events")):
    line(f"M{x},968 H{x + 40}", kind)
    text(x + 52, 973, t, 15, 400, MUTED, "start")
save("security-architecture.svg")
