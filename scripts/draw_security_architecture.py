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
    PANEL,
    ZONE,
    a,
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

W, H = 1440, 1190
begin(W, H, top=40)

Y1, Y2, Y3 = 165, 390, 540  # rows: model calls; tool calls; workflows and approvals
UX, AX, XT = 95, 310, 424  # people; application; shared route for tool calls
S1, S2, S3 = 540, 695, 850  # tool gateway
CX, BX, XR = 1085, 1230, 1198  # Composio; business systems and the route to them
LANE = 630  # identity and approvals
BOTTOM, FW = 672, 704  # the upper half ends; the guardrail framework starts
AUDIT, PLAT = 952, 1058  # audit trail; platform services

# ---------------------------------------------------------------- boundaries
box(200, 56, 748, 860, "none", ZONE, 1.4, "8 5")
text(216, 906, "Your cloud", 15, 500, MUTED, "start")
panel(225, 76, 170, BOTTOM - 76, "Application")
box(232, 112, 156, 230, "#fff", "#D1D5DB")
box(452, 76, 484, BOTTOM - 76, "#E6F1FB", "#0F62AE", 1.8)
text(694, 103, "Security and governance layer", 18, 700)
box(470, 120, 448, 90, "#fff", "#C7DCEF")
box(470, 244, 448, 412, "#fff", "#C7DCEF")
text(694, 274, "Tool gateway", 16, 600)
box(1010, 62, 400, 148, "#fff", BOX, 1.4, "7 4")
text(1210, 90, "Model set", 16, 600)
box(1010, 244, 150, BOTTOM - 244, "#E6F1FB", "#0F62AE", 1.8)
panel(225, FW, 711, 182, "Shared guardrail framework, used by every agent")

# ---------------------------------------------------------------- components
node(UX, Y2, person, "Employee")
node(UX, 514, identity, "Identity provider")
node(UX, LANE - 6, person, "Approver")

# each agent, with its own policy for the three stages
for y, name in ((118, "HR Agent"), (193, "IT Agent"), (268, "General Agent")):
    box(238, y, 144, 68, "#fff", "#7C5CD6", 1.4)
    small(agent, 0.5)(256, y + 25)
    text(274, y + 28, name, 15, 500, INK, "start")
    for k, stage in enumerate(("before", "during", "after")):
        a(f'<rect x="{242 + 46 * k}" y="{y + 42}" width="44" height="20" rx="10" fill="{PANEL}"/>')
        text(264 + 46 * k, y + 56, stage, 12, 500, MUTED)
node(AX, Y2, branch, "Intake and routing")
node(AX, Y3, steps, "Fixed workflows")

shield(608, Y1)
text(646, Y1 + 6, "LLM gateway", 16.5, 500, INK, "start")
node(S1, Y2, person, "Verified identity")
node(S2, Y2, verdict, "Authorization")
node(S3, Y2, gauge, "Safe execution")
node(S2, Y3, approve, "Human approval")

for x, mark, name in ((1058, "claude", "Claude"), (1134, "openai", "GPT"), (1210, "gemini", "Gemini"), (1286, "meta", "Llama"), (1362, "mistral", "Mistral")):
    brand(mark, x, 142, 40)
    text(x, 192, name, 15.5, 500)

composio(1026, 256)
node(CX, Y2, person, "User session")
node(CX, 500, server, "Tool execution")
node(CX, 606, key, "Token vault")

text(BX + 90, 235, "Business systems", 16, 600)
for k, (icon, name) in enumerate(((people, "HR system"), (ticket, "IT service desk"), (lock, "Access management"), (database, "Data sources"))):
    box(BX, 246 + 109 * k, 180, 99, "#fff", BOX)
    node(BX + 90, 284 + 109 * k, small(icon, 0.9), name)

# the checks every agent shares
for x, title, first, second in (
    (237, "Before execution", (monitor, "Threat", "detection"), (shield, "Input", "screening")),
    (470, "During execution", (gauge, "Execution", "limits"), (steps, "Approval", "rules")),
    (703, "After execution", (verdict, "Response", "check"), (lock, "Leak", "prevention")),
):
    box(x, FW + 38, 221, 132, "#fff", "#D1D5DB")
    text(x + 110, FW + 59, title, 15, 600)
    for dx, (icon, *name) in ((58, first), (163, second)):
        small(icon, 0.75)(x + dx, FW + 91)
        for k, word in enumerate(name):
            text(x + dx, FW + 132 + 19 * k, word, 16, 500)

box(40, AUDIT, 1370, 86, "#F3F4F6", "#334155", 1.6)
small(ledger, 0.95)(80, AUDIT + 43)
text(114, AUDIT + 38, "End-to-end", 16.5, 600, INK, "start")
text(114, AUDIT + 59, "audit trail", 16.5, 600, INK, "start")
for k, name in enumerate(("Request", "Routing", "Model call", "Decision", "Approval", "Tool call", "Result")):
    x = 232 + 134 * k
    box(x, AUDIT + 24, 110, 38, "#fff", "#CBD5E1")
    text(x + 55, AUDIT + 49, name, 15.5, 500)
    if k:
        line(f"M{x - 23},{AUDIT + 43} H{x - 2}")
small(monitor, 0.95)(1296, AUDIT + 44)
text(1334, AUDIT + 50, "SIEM", 16.5, 600, INK, "start")

panel(40, PLAT, 1370, 76, "")
text(62, PLAT + 44, "Platform services", 16, 600, INK, "start")
for x, icon, name in ((318, database, "State store"), (580, key, "Secrets manager"), (860, chart, "Monitoring and alerts"), (1126, flask, "Model evaluation")):
    small(icon, 0.9)(x, PLAT + 38)
    text(x + 36, PLAT + 44, name, 16.5, 500, INK, "start")

# ---------------------------------------------------------------- flows
# requests and model calls
line(f"M{UX + 36},{Y2} H{AX - 34}", both=True)
label(168, Y2 - 12, "request")
line(f"M{AX},{Y2 - 26} V345")
line(f"M{AX},{Y2 + 62} V{Y3 - 30}")
line(f"M391,{Y1} H467", both=True)
label(424, Y1 - 28, "model", "calls")
line(f"M921,{Y1} H1007", both=True)
label(979, Y1 - 28, "masked", "text")

# tool calls: identity, authorization, approval when sensitive, then Composio
line(f"M391,300 H{XT} V{Y3} H{AX + 34}", both=True)
line(f"M{XT},{Y2} H{S1 - 32}")
dot(XT, Y2)
label(XT - 6, Y2 - 40, "tool", "calls", anchor="end")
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
label(AX, LANE + 21, "identity, approvals", fill=IDENT)

# audit trail
for x, y in ((580, 919), (CX, BOTTOM + 3)):  # everything in your cloud, and Composio
    line(f"M{x},{y} V{AUDIT - 3}", "logs")
line(f"M1149,{AUDIT + 43} H1264", "logs")
# the framework wraps every agent and sets what the gateways enforce
for x in (AX, 694):
    line(f"M{x},{FW - 3} V{BOTTOM + 3}", both=True)

# ---------------------------------------------------------------- steps
for x, y, n in ((UX - 48, Y2 - 26, 1), (AX - 54, Y2 - 30, 2), (232, 112, 3), (470, 120, 4), (470, 244, 5),
                (S2 - 48, Y3 - 22, 6), (1010, 244, 7), (BX, 246, 8), (225, FW, 9), (40, AUDIT, 10), (40, PLAT, 11)):
    badge(x, y, n)

# ---------------------------------------------------------------- legend
for x, kind, t in ((230, "sync", "request or call"), (440, "ident", "identity and approvals"), (690, "logs", "audit events")):
    line(f"M{x},1162 H{x + 40}", kind)
    text(x + 52, 1167, t, 15, 400, MUTED, "start")
a(f'<rect x="890" y="1151" width="44" height="20" rx="10" fill="{PANEL}"/>')
text(946, 1167, "the agent's own guardrail policy", 15, 400, MUTED, "start")
save("security-architecture.svg")
