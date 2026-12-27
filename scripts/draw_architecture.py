"""Draws docs/architecture.svg: the working prototype in this repository, as it is today.

Run: python scripts/draw_architecture.py

Everything shown exists in the code; the component table in docs/architecture.md says where.
Each agent card carries its own guardrail policy (policy.AGENTS) for before, during and after
it runs; the grey framework below holds the checks every agent shares. Blue marks the controlled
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
    composio,
    database,
    dot,
    gauge,
    key,
    label,
    ledger,
    lens,
    line,
    lock,
    node,
    panel,
    person,
    save,
    server,
    shield,
    small,
    steps,
    text,
    verdict,
)

W, H = 1510, 1000
begin(W, H)

R1, R2, R3 = 136, 322, 425  # rows: model calls; requests and tool calls; workflows and the LLM classifier
UX, SX = 65, 174  # people; Slack
G1, G2, AX = 372, 505, 702  # rules; router; agents
T1, T2 = 925, 1040  # tool authorization, tool execution
CX, PX = 1227, 1406  # Composio; business systems
XL, XT, XR = 580, 832, 1317  # shared routes: from the router, to the tool gateway, to business systems
TOP, MID, BOTTOM = 72, 230, 506  # the upper half
FW, FR, FE = 548, 655, 750  # the shared framework: top, icon row, bottom
APPR = 775  # lane for approvals
BEFORE, DURING, AFTER = 317, 578, 839  # the framework's three columns
APX = 645  # human approval


def mark(name, size=42):
    return lambda x, y: brand(name, x, y, size)


# ---------------------------------------------------------------- boundaries
box(130, TOP, 88, 758, "#fff", BOX)
box(288, 20, 834, 780, "none", ZONE, 1.4, "8 5")
text(304, 48, "Helpdesk: one Python process", 15, 500, MUTED, "start")
box(305, 170, 255, BOTTOM - 170, "#fff", BOX)
text(432, 197, "Intake and routing", 16, 600)
box(600, TOP, 205, BOTTOM - TOP, "#fff", BOX)
text(AX, TOP + 27, "Agents and workflows", 16, 600)
box(860, TOP, 247, 128, "#E6F1FB", "#0F62AE", 1.8)
box(860, MID, 247, BOTTOM - MID, "#E6F1FB", "#0F62AE", 1.8)
text(983, MID + 28, "Tool gateway", 16, 600)
box(1152, TOP, 328, 128, "#fff", BOX)
box(1152, MID, 150, 412, "#E6F1FB", "#0F62AE", 1.8)
box(1332, MID, 148, 197, "#fff", BOX)
box(1332, 445, 148, 197, "#fff", BOX)
panel(305, FW, 802, FE - FW, "")
text(1095, FW + 27, "Shared guardrail framework, used by every agent", 16, 600, INK, "end")

# ---------------------------------------------------------------- components
node(UX, 245, person, "Employee")
node(UX, APPR, person, "Approver")
node(SX, 245, mark("slack"), "Slack")

node(G1, R2, ledger, "Rules")
node(G2, R2, branch, "Router")
node(G1, R3, lens, "LLM classifier")

# each agent, with its own policy for the three stages
for y, name in ((110, "HR Agent"), (204, "IT Agent"), (298, "General Agent")):
    box(612, y, 181, 84, "#fff", "#7C5CD6", 1.4)
    small(agent, 0.6)(637, y + 29)
    text(660, y + 33, name, 16.5, 500, INK, "start")
    for k, stage in enumerate(("before", "during", "after")):
        x = 620 + 56 * k
        a(f'<rect x="{x}" y="{y + 53}" width="53" height="22" rx="11" fill="{PANEL}"/>')
        text(x + 26.5, y + 68.5, stage, 13, 500, MUTED)
node(AX, R3, steps, "Fixed workflows")
label(AX, R3 + 70, "address, onboarding")

small(shield, 0.9)(917, R1)
text(953, R1 + 6, "LLM gateway", 16, 600, INK, "start")
node(T1, R2, verdict, "Authorization")
node(T2, R2, gauge, "Execution")

# the checks every agent shares
for x, title in ((BEFORE, "Before execution"), (DURING, "During execution"), (AFTER, "After execution")):
    box(x, 590, 249 if x != AFTER else 256, 148, "#fff", "#D1D5DB")
    text(x + (165 if x == DURING else 125), 612, title, 15, 600)  # clear of the approved-calls line
for x, icon, name, note in (
    (380, person, "Identity", "active employee"),
    (505, shield, "Screening", "mask and flag"),
    (APX, approve, "Human approval", "sensitive changes"),
    (768, gauge, "Limits", "tools, turns"),
    (903, verdict, "Answer check", "claims, numbers"),
    (1030, lock, "Leak check", "personal data"),
):
    small(icon, 0.85)(x, FR - 3)
    text(x, FR + 44, name, 16.5, 500)
    label(x, FR + 65, note)

brand("claude", 1282, R1, 46)
text(1318, R1 + 6, "Claude", 16.5, 600, INK, "start")
composio(1168, MID + 12)
node(CX, R2 + 10, person, "User session")
node(CX, R2 + 126, server, "Tool execution")
node(CX, R2 + 234, key, "OAuth tokens")
label(CX, R2 + 305, "from user sign-in")
node(PX, 310, mark("googlesheets"), "Google Sheets")
label(PX, 381, "HR records")
node(PX, 525, mark("github"), "GitHub")
label(PX, 596, "IT tickets")

box(305, 840, 270, 86, "#fff", "#334155", 1.4)
small(ledger, 0.9)(344, 883)
text(378, 879, "Sample data", 16.5, 600, INK, "start")
label(378, 900, "roster, policies, PTO days", anchor="start")
box(605, 840, 875, 86, "#fff", "#334155", 1.4)
brand("postgresql", 652, 883, 40)
text(684, 889, "PostgreSQL", 16.5, 600, INK, "start")
for x, icon, name, note in (
    (850, database, "Working state", "requests, approvals"),
    (1072, ledger, "Audit log", "every agent, append-only"),
    (1312, database, "Model cache", "past responses"),
):
    small(icon, 0.8)(x, 883)
    text(x + 30, 879, name, 16.5, 500, INK, "start")
    label(x + 30, 900, note, anchor="start")

# ---------------------------------------------------------------- flows
# request in, checked reply out
line(f"M{UX + 36},245 H{SX - 28}", both=True)
line(f"M221,{R2} H{G1 - 26}")
label(253, R2 - 12, "request")
line(f"M597,{R1} H221")
label(432, R1 - 12, "checked reply")
# rules decide the clear requests, the model the rest
line(f"M{G1 + 26},{R2} H{G2 - 32}")
label(434, R2 - 12, "clear")
line(f"M{G1},{R2 + 58} V{R3 - 26}")
label(G1 + 12, R2 + 78, "unclear", anchor="start")
line(f"M{G1 + 30},{R3} H{G2} V{R2 + 62}")
line(f"M535,167 V54 H983 V{TOP - 3}", both=True)
label(AX, 44, "classify")
# the router picks an agent, a workflow or a person
line(f"M{G2 + 34},{R2} H609")
line(f"M{XL},{R2} V{R3} H{AX - 34}")
line(f"M{XL},{R3} V{FR} H{APX - 26}")
dot(XL, R2)
dot(XL, R3)
label(XL - 10, 533, "sensitive requests", anchor="end")
# the shared framework wraps every agent
line(f"M618,{FW - 3} V{BOTTOM + 3}", both=True)
# model calls
line(f"M796,{R1} H889", both=True)
label(XT, R1 - 30, "model", "calls")
line(f"M1110,{R1} H1252", both=True)
label(1200, R1 - 12, "masked text")
# tool calls: the agents', the workflows' and approved ones are all authorized first
line(f"M796,{R2} H{T1 - 36}")
line(f"M{AX + 34},{R3} H{XT} V{R2}", end=False)
dot(XT, R2)
label(XT, R2 - 30, "tool", "calls")
line(f"M{APX},{FR - 30} V528 H{T1} V{R2 + 62}")
label(APX + 200, 521, "approved calls")
line(f"M{T1 + 40},{R2} H{T2 - 32}")
line(f"M{T2 + 32},{R2} H{CX - 32}", both=True)
line(f"M{CX},{R2 + 64} V{R2 + 96}")
line(f"M{CX},{R2 + 206} V{R2 + 186}")
line(f"M{CX + 32},{R2 + 126} H{XR}", both=True, end=False)
line(f"M1329,310 H{XR} V525 H1329", both=True)
dot(XR, R2 + 126)
# approvals: from the approver in Slack, never through an agent
line(f"M{UX + 36},{APPR} H127", "ident", both=True)
line(f"M221,{APPR} H{APX} V{FR + 74}", "ident", both=True)
label(432, APPR - 8, "approvals", fill=IDENT)
# data
line("M440,837 V803")
line("M983,803 V837", both=True)
label(995, 826, "every step", anchor="start")

# ---------------------------------------------------------------- steps, as numbered in the README
for x, y, n in ((UX - 40, 212, 1), (305, 170, 2), (600, TOP, 3), (1152, MID, 4), (1095, 590, 5), (605, 840, 6)):
    badge(x, y, n)

# ---------------------------------------------------------------- legend
for x, kind, t in ((250, "sync", "request, call or data"), (492, "ident", "approvals")):
    line(f"M{x},965 H{x + 40}", kind)
    text(x + 52, 970, t, 15, 400, MUTED, "start")
a(f'<rect x="650" y="954" width="53" height="22" rx="11" fill="{PANEL}"/>')
text(715, 970, "the agent's own guardrail policy", 15, 400, MUTED, "start")
box(975, 954, 40, 22, "#E6F1FB", "#0F62AE", 1.8)
text(1027, 970, "controlled path to models and tools", 15, 400, MUTED, "start")
save("architecture.svg")
