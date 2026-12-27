"""Draws docs/architecture.svg: the working prototype in this repository, as it is today.

Run: python scripts/draw_architecture.py

Everything shown exists in the code; the component table in docs/architecture.md says where.
Guardrails are drawn as gates on the flows they check: requests in, calls to models and tools,
replies out. Each agent's own limits are in policy.AGENTS. Labels name things only; the README explains them. Blue marks the controlled
path to models and tools. All of it is one module, src/helpdesk/gateway/, drawn by role.
The production design is docs/security-architecture.svg.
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
    composio,
    database,
    dot,
    guard,
    key,
    label,
    ledger,
    lens,
    line,
    node,
    person,
    save,
    server,
    shield,
    small,
    steps,
    text,
    verdict,
)

W, H = 1582, 940
begin(W, H)

R1, R2, R3 = 182, 370, 480  # rows: model calls and replies; requests and tool calls; workflows and the LLM classifier
UX, SX = 56, 154  # people; Slack
IN, RUN = 324, 899  # guardrails: requests and replies; calls to models and tools
G1, G2, AX = 437, 557, 747  # rules; router; agents
T1, T2 = 1007, 1127  # tool authorization, Composio SDK
CX, PX = 1312, 1487  # Composio; business systems
XL, XT, XR = 634, 862, 1402  # shared routes: from the router, to the tool gateway, to business systems
BOTTOM = 560  # the main row of boxes
APPR = 640  # human approval


def sdk(x, y):
    box(x - 21, y - 21, 42, 42, "#0F0F0F", "#0F0F0F")
    brand("composio", x, y, 28)


def mark(name, size=42):
    return lambda x, y: brand(name, x, y, size)


# ---------------------------------------------------------------- boundaries
box(112, 100, 84, 622, "#fff", BOX)
box(270, 20, 934, 722, "none", ZONE, 1.4, "8 5")
text(286, 46, "Helpdesk application", 15, 500, MUTED, "start")
box(372, 240, 242, BOTTOM - 240, "#fff", BOX)
text(493, 267, "Intake and routing", 16, 600)
box(657, 100, 180, BOTTOM - 100, "#fff", BOX)
text(AX, 127, "Agents and workflows", 16, 600)
box(657, 588, 180, 134, "#fff", BOX)
box(947, 118, 240, 128, "#E6F1FB", "#0F62AE", 1.8)
box(947, 278, 240, BOTTOM - 278, "#E6F1FB", "#0F62AE", 1.8)
text(1067, 306, "Tool gateway", 16, 600)
box(1237, 118, 320, 128, "#fff", BOX)
box(1237, 278, 150, 402, "#E6F1FB", "#0F62AE", 1.8)
box(1417, 278, 140, 192, "#fff", BOX)
box(1417, 488, 140, 192, "#fff", BOX)

# ---------------------------------------------------------------- components
node(UX, R2, person, "Employee")
node(UX, APPR, person, "Approver")
node(SX, R2, mark("slack"), "Slack")

node(G1, R2, ledger, "Rules")
node(G2, R2, branch, "Router")
node(G1, R3, lens, "LLM classifier")

for y, name in ((142, "HR Agent"), (236, "IT Agent"), (330, "General Agent")):
    box(667, y, 160, 80, "#fff", "#7C5CD6", 1.4)
    small(agent, 0.65)(691, y + 43)
    text(714, y + 46, name, 16, 500, INK, "start")
node(AX, R3, steps, "Fixed workflows")
node(AX, APPR, approve, "Human approval")

small(shield, 0.9)(1003, R1)
text(1039, R1 + 6, "LLM gateway", 16, 600, INK, "start")
node(T1, R2, verdict, "Authorization")
node(T2, R2, sdk, "Composio", "SDK")

brand("claude", 1362, R1, 46)
text(1398, R1 + 6, "Claude", 16.5, 600, INK, "start")
composio(1253, 290)
node(CX, R2 + 8, person, "User session")
node(CX, 494, server, "Tool execution")
node(CX, 604, key, "OAuth tokens")
node(PX, 350, mark("googlesheets"), "Google Sheets")
label(PX, 421, "HR records")
node(PX, 560, mark("github"), "GitHub")
label(PX, 631, "IT tickets")

box(372, 782, 270, 86, "#fff", "#334155", 1.4)
small(ledger, 0.9)(411, 825)
text(445, 821, "Sample data", 16.5, 600, INK, "start")
label(445, 842, "roster, policies, PTO days", anchor="start")
box(682, 782, 875, 86, "#fff", "#334155", 1.4)
brand("postgresql", 729, 825, 40)
text(761, 831, "PostgreSQL", 16.5, 600, INK, "start")
for x, icon, name in (
    (927, database, "Requests and approvals"),
    (1189, ledger, "Audit log"),
    (1341, database, "Model response cache"),
):
    small(icon, 0.8)(x, 825)
    text(x + 30, 831, name, 16.5, 500, INK, "start")

# ---------------------------------------------------------------- guardrails: gates on the flows
guard(IN, R1 - 40, R1 + 40, "Output")
guard(IN, R2 - 46, R2 + 46, "Input")
guard(RUN, R1 - 40, R2 + 46, "Runtime")

# ---------------------------------------------------------------- flows
# request in, reply out
line(f"M{UX + 34},{R2} H{SX - 26}", both=True)
line(f"M199,{R2} H{G1 - 26}")
label(233, R2 - 12, "request")
line(f"M654,{R1} H199")
label(233, R1 - 12, "reply")
# rules decide the clear requests, the model the rest
line(f"M{G1 + 26},{R2} H{G2 - 32}")
line(f"M{G1},{R2 + 58} V{R3 - 26}")
label(G1 + 12, R2 + 77, "if unclear", anchor="start")
line(f"M{G1 + 30},{R3} H{G2} V{R2 + 62}")
line(f"M{G2},237 V54 H1067 V115", both=True)
label(AX, 44, "classification")
# the router picks an agent, a workflow or a person
line(f"M{G2 + 34},{R2} H654")
line(f"M{XL},{R2} V{R3} H{AX - 34}")
line(f"M{XL},{R3} V{APPR - 15} H{AX - 28}")
dot(XL, R2)
dot(XL, R3)
label(XL - 10, APPR - 20, "sensitive requests", anchor="end")
# model calls
line(f"M840,{R1} H944", both=True)
label(XT + 3, R1 - 30, "model", "calls")
line(f"M1190,{R1} H1332", both=True)
label(1287, R1 - 30, "personal data", "masked")
# tool calls: the agents', the workflows' and approved ones are all authorized first
line(f"M840,{R2} H{T1 - 36}")
line(f"M{AX + 34},{R3} H{XT}", end=False)
line(f"M{AX + 28},{APPR} H{XT} V{R2}", end=False)
dot(XT, R2)
dot(XT, R3)
label(XT + 3, R2 - 30, "tool", "calls")
line(f"M{T1 + 40},{R2} H{T2 - 26}")
line(f"M{T2 + 26},{R2} H{CX - 32}", both=True)
line(f"M{CX},{R2 + 64} V466")
line(f"M{CX},574 V554")
line(f"M{CX + 32},494 H{XR}", both=True, end=False)
line(f"M1414,360 H{XR} V570 H1414", both=True)
dot(XR, 494)
# approvals: from the approver in Slack, never through an agent
line(f"M{UX + 34},{APPR} H109", "ident", both=True)
line(f"M199,{APPR + 12} H{AX - 28}", "ident", both=True)
label(493, APPR + 32, "approvals", fill=IDENT)
# data
line("M507,779 V745")
line("M1067,745 V779", both=True)

# ---------------------------------------------------------------- steps, as numbered in the README
for x, y, n in ((UX - 36, R2 - 34, 1), (372, 240, 2), (657, 100, 3), (1237, 278, 4), (IN - 34, R1 - 103, 5), (682, 782, 6)):
    badge(x, y, n)

# ---------------------------------------------------------------- legend
for x, kind, t in ((600, "sync", "requests and data"), (840, "ident", "approvals")):
    line(f"M{x},905 H{x + 40}", kind)
    text(x + 52, 910, t, 15, 400, MUTED, "start")
save("architecture.svg")
