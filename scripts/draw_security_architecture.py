"""Draws docs/security-architecture.svg: the production security architecture in SECURITY.md.

Run: python scripts/draw_security_architecture.py

This is a target design, not the as-is system (that is docs/architecture.svg). Layout
follows the Azure Architecture Center style: a dashed boundary per trust zone, grey panels
for groups, labelled icons, numbered steps, and business systems on the right.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brand_icons import BRANDS

W, H = 1500, 850
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
INK, MUTED, PANEL, ZONE, BOX, STEP = "#111827", "#5B6472", "#F2F2F2", "#8FB3D9", "#A3A3A3", "#107C10"
o: list[str] = []
a = o.append


def text(x, y, t, size=13, weight=400, fill=INK, anchor="middle"):
    t = t.replace("&", "&amp;").replace("<", "&lt;")
    a(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{t}</text>')


def line(d, dash="", color=INK, both=False, end=True):
    m = "k" if color == INK else "g"
    ends = (f' marker-end="url(#{m})"' if end else "") + (f' marker-start="url(#{m})"' if both else "")
    st = {"": "", "dash": ' stroke-dasharray="8 5"', "dot": ' stroke-dasharray="2 5" stroke-linecap="round"'}[dash]
    a(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.8"{st}{ends}/>')


def label(x, y, *lines, anchor="middle"):
    for k, t in enumerate(lines):
        text(x, y + 16 * k, t, 12, 400, MUTED, anchor)


def zone(x, y, w, h, title):
    a(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="{ZONE}" stroke-width="1.4" stroke-dasharray="8 5"/>')
    text(x + 14, y + h - 14, title, 13, 500, MUTED, "start")


def panel(x, y, w, h, title):
    a(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{PANEL}"/>')
    text(x + w / 2, y + 25, title, 14, 500)


def badge(x, y, n):
    a(f'<circle cx="{x}" cy="{y}" r="15" fill="{STEP}"/>')
    text(x, y + 5, str(n), 14, 700, "#fff")


# ---------------------------------------------------------------- icons, about 48px, centred on (x, y)
def person(x, y):
    a(f'<path d="M{x - 26},{y + 27} a26,27 0 0 1 52,0 z" fill="url(#blue)"/><path d="M{x - 8},{y + 2} l8,15 l8,-15 z" fill="#fff"/>'
      f'<circle cx="{x}" cy="{y - 13}" r="14" fill="url(#cyan)"/>')


def identity(x, y):
    a(f'<path d="M{x},{y - 28} L{x + 28},{y} L{x},{y + 28} L{x - 28},{y} z" fill="url(#cyan)"/>'
      f'<path d="M{x},{y - 28} L{x + 28},{y} L{x},{y + 28} z" fill="url(#navy)"/>'
      f'<circle cx="{x}" cy="{y - 5}" r="6" fill="#fff"/><path d="M{x - 10},{y + 12} a10,10 0 0 1 20,0 z" fill="#fff"/>')


def cloud(x, y):
    a(f'<path d="M{x - 17},{y + 17} a13,13 0 0 1 -2,-26 a19,19 0 0 1 36,-3 a15,15 0 0 1 2,29 z" fill="#fff" stroke="url(#blue)" stroke-width="5"/>'
      f'<path d="M{x - 9},{y + 4} h16 m-6,-6 l6,6 l-6,6" fill="none" stroke="#6D4AC7" stroke-width="3.4"/>')


def shield(x, y):
    a(f'<path d="M{x},{y - 28} l23,8 v15 c0,17 -11,27 -23,33 c-12,-6 -23,-16 -23,-33 v-15 z" fill="url(#cyan)"/>'
      f'<path d="M{x},{y - 28} l23,8 v15 c0,17 -11,27 -23,33 z" fill="url(#blue)"/>'
      f'<path d="M{x - 10},{y} l7,8 l13,-16" fill="none" stroke="#fff" stroke-width="4"/>')


def agent(x, y):
    a(f'<path d="M{x},{y - 17} v-9" stroke="#5B3DB8" stroke-width="3"/><circle cx="{x}" cy="{y - 27}" r="4" fill="#9B7BEA"/>'
      f'<rect x="{x - 25}" y="{y - 17}" width="50" height="38" rx="10" fill="url(#violet)"/>'
      f'<circle cx="{x - 10}" cy="{y - 1}" r="5" fill="#fff"/><circle cx="{x + 10}" cy="{y - 1}" r="5" fill="#fff"/>'
      f'<path d="M{x - 8},{y + 12} h16" stroke="#fff" stroke-width="3"/>')


def approve(x, y):
    a(f'<rect x="{x - 21}" y="{y - 24}" width="42" height="50" rx="5" fill="url(#blue)"/>'
      f'<rect x="{x - 10}" y="{y - 29}" width="20" height="10" rx="3" fill="#0B4A8F"/>'
      f'<rect x="{x - 15}" y="{y - 14}" width="30" height="33" rx="2" fill="#fff"/>'
      f'<path d="M{x - 8},{y + 2} l6,7 l11,-14" fill="none" stroke="{STEP}" stroke-width="4"/>')


def key(x, y, s=1.0):
    a(f'<g transform="translate({x},{y}) scale({s})"><circle cx="0" cy="-11" r="15" fill="url(#gold)"/><circle cx="0" cy="-15" r="4.5" fill="#fff"/>'
      f'<path d="M-5,2 h10 v22 l-5,5 l-5,-5 z" fill="url(#gold)"/><path d="M5,10 h6 M5,18 h6" stroke="#D98E04" stroke-width="4"/></g>')


def database(x, y, s=1.0):
    a(f'<g transform="translate({x},{y}) scale({s})"><path d="M-21,-18 v36 a21,8 0 0 0 42,0 v-36 z" fill="url(#blue)"/>'
      f'<ellipse cx="0" cy="-18" rx="21" ry="8" fill="#8BE3FA"/><path d="M-11,2 h22 M-11,11 h22" stroke="#fff" stroke-width="3"/></g>')


def monitor(x, y):
    a(f'<rect x="{x - 27}" y="{y - 24}" width="54" height="38" rx="4" fill="url(#navy)"/>'
      f'<path d="M{x - 20},{y - 2} h9 l5,-12 l8,20 l5,-8 h12" fill="none" stroke="#7FE0F8" stroke-width="3"/>'
      f'<path d="M{x - 11},{y + 24} h22 M{x},{y + 14} v10" stroke="#5B6472" stroke-width="4"/>')


def people(x, y):
    a(f'<rect x="{x - 26}" y="{y - 20}" width="52" height="40" rx="5" fill="url(#blue)"/><circle cx="{x - 11}" cy="{y - 5}" r="6" fill="#fff"/>'
      f'<path d="M{x - 21},{y + 12} a10,10 0 0 1 20,0 z" fill="#fff"/><path d="M{x + 5},{y - 7} h14 M{x + 5},{y + 1} h14 M{x + 5},{y + 9} h9" stroke="#fff" stroke-width="3"/>')


def ticket(x, y):
    a(f'<path d="M{x - 27},{y - 17} h54 v11 a6,6 0 0 0 0,12 v11 h-54 v-11 a6,6 0 0 0 0,-12 z" fill="url(#cyan)"/>'
      f'<path d="M{x - 13},{y - 5} h26 M{x - 13},{y + 5} h17" stroke="#fff" stroke-width="3.4"/>')


def lock(x, y):
    a(f'<path d="M{x - 11},{y - 4} v-9 a11,11 0 0 1 22,0 v9" fill="none" stroke="#5B6472" stroke-width="5"/>'
      f'<rect x="{x - 19}" y="{y - 5}" width="38" height="29" rx="4" fill="url(#navy)"/><circle cx="{x}" cy="{y + 7}" r="4" fill="#fff"/><path d="M{x},{y + 8} v8" stroke="#fff" stroke-width="3"/>')


def brand(name, x, y, size):
    vb, colour, d = BRANDS[name]
    a(f'<path transform="translate({x - size / 2},{y - size / 2}) scale({size / vb})" fill="{colour}" d="{d}"/>')


def node(x, y, icon, name, *sub):
    icon(x, y)
    text(x, y + 47, name, 14, 600)
    label(x, y + 64, *sub)


def part(y, name, sub, icon):
    """One Composio layer: a white row with its icon, name and role."""
    a(f'<rect x="{PX + 16}" y="{y - 29}" width="{PW - 32}" height="58" fill="#fff" stroke="#D4D4D4"/>')
    icon(PX + 46, y)
    text(PX + 76, y - 4, name, 14, 600, INK, "start")
    text(PX + 76, y + 14, sub, 12, 400, MUTED, "start")


def small(draw, s):
    return lambda x, y: (a(f'<g transform="translate({x},{y}) scale({s})">'), draw(0, 0), a("</g>"))


a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H - 45}" viewBox="0 45 {W} {H - 45}" font-family="{FONT}"><defs>')
for gid, c1, c2 in (("cyan", "#5FDDF7", "#2BB3DC"), ("blue", "#2FA4E7", "#0F62AE"), ("navy", "#1F6FBF", "#0A3D7A"),
                    ("violet", "#9B7BEA", "#5B3DB8"), ("gold", "#FFD25A", "#EFA00B")):
    a(f'<linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/></linearGradient>')
for mid, c in (("k", INK), ("g", "#7A7A7A")):
    a(f'<marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
      f'<path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>')
a(f'</defs><rect width="{W}" height="{H}" fill="#fff"/>')
GREY = "#7A7A7A"

Y = 345  # the main request path
UX, AX, GX, MX = 100, 330, 545, 725  # users, API gateway, policy gateway and agent, model
PX, PW = 900, 290  # Composio panel
BX, BW = 1300, 170  # business systems

# ---------------------------------------------------------------- zones and panels
zone(225, 70, 595, 745, "Company cloud · private network")
panel(250, 95, 160, 495, "Entry")
panel(440, 95, 355, 495, "Agent application")
panel(250, 625, 545, 145, "Security services")
zone(PX - 25, 70, PW + 50, 745, "Composio Enterprise · in your cloud (BYOC)")
panel(PX, 95, PW, 675, "")

# ---------------------------------------------------------------- nodes
node(UX, 130, identity, "Identity provider", "SSO, MFA, leaver events")
node(UX, Y, person, "Employee", "Slack or Teams")
node(UX, 500, person, "Approver", "Slack or Teams")
node(AX, Y, cloud, "API gateway", "WAF, rate limits,", "verified sender")
node(GX, 170, agent, "Agent", "isolated, no credentials")
node(MX, 170, lambda x, y: brand("claude", x, y, 48), "Claude", "private endpoint")
node(GX, Y, shield, "Policy gateway", "")
node(GX, 500, approve, "Approval service", "runs only what was approved")
node(340, 690, key, "Secrets and keys", "vault, KMS")
node(525, 690, database, "Audit log", "append-only")
node(705, 690, monitor, "SIEM", "alerts, response")

a(f'<rect x="{PX + 22}" y="112" width="48" height="48" rx="10" fill="#0F0F0F"/>')
brand("composio", PX + 46, 136, 32)
text(PX + 84, 133, "Composio", 18, 700, INK, "start")
text(PX + 84, 152, "Agent infrastructure layer", 12.5, 400, MUTED, "start")
part(Y, "Session policy", "one user, allowed tools only", small(shield, 0.62))
part(255, "User connections", "OAuth consent, per person", small(person, 0.62))
part(435, "Firewall *", "injection and content checks", small(lock, 0.7))
part(525, "Tool execution", "calls run as the user", small(cloud, 0.68))
part(615, "Token vault", "encrypted, never returned", lambda x, y: key(x, y, 0.68))
part(705, "Execution logs", "every call, allowed or denied", lambda x, y: database(x, y, 0.68))

text(BX + BW / 2, 165, "Business systems", 14.5, 700)
for y, icon, name, sub in ((250, people, "HR system", "records"), (400, ticket, "IT service desk", "tickets"), (550, lock, "Access management", "roles, groups")):
    a(f'<rect x="{BX}" y="{y - 62}" width="{BW}" height="130" fill="#fff" stroke="{BOX}" stroke-width="1.4"/>')
    node(BX + BW / 2, y - 14, icon, name, sub)

# ---------------------------------------------------------------- flows
line(f"M{UX + 34},{Y} H{AX - 36}")
label(190, Y - 10, "request")
line(f"M{UX},{Y - 36} V206", "dot", GREY)
label(UX + 10, 262, "sign in", anchor="start")
line(f"M{AX},{Y - 34} V130 H{UX + 38}", "dot", GREY, both=True)
label(AX + 10, 215, "verify user", anchor="start")
line(f"M{AX + 36},{Y} H{GX - 32}")
line(f"M{GX},{Y - 36} V246", both=True)
label(GX + 10, 276, "model and", "tool calls", anchor="start")
line(f"M{GX + 32},{Y - 14} H{MX} V246", both=True)
label(MX - 10, 300, "masked text", anchor="end")
line(f"M{GX + 32},{Y} H{PX + 13}")
label(690, Y + 18, "authorized call, user ID")
line(f"M{GX},{Y + 58} V466", both=True)
label(GX + 10, 435, "sensitive changes", anchor="start")
line(f"M{UX + 34},500 H{AX} V{Y + 88}", "dash", GREY)
label(180, 490, "decision")
line(f"M{GX - 60},590 V622", "dash", GREY)
label(GX - 50, 612, "secrets, events", anchor="start")
line(f"M{PX + PW / 2},{Y + 29} V{435 - 31}")
line(f"M{PX + PW / 2},{435 + 29} V{525 - 31}")
line(f"M{PX + PW / 2},{615 - 29} V{525 + 31}")
line(f"M{PX + 13},705 H738", "dash", GREY)
label(847, 690, "logs")
XR = 1262
line(f"M{PX + PW - 16},525 H{BX - 3}")
line(f"M{XR},525 V240 H{BX - 3}")
line(f"M{XR},400 H{BX - 3}")
for y in (400, 525):
    a(f'<circle cx="{XR}" cy="{y}" r="3.5" fill="{INK}"/>')

# ---------------------------------------------------------------- steps
for x, y, n in ((UX + 42, Y - 38, 1), (AX - 46, Y - 40, 2), (GX - 46, Y - 40, 3), (GX - 46, 462, 4), (PX, 95, 5), (BX, 188, 6), (250, 625, 7)):
    badge(x, y, n)

# ---------------------------------------------------------------- legend
line("M250,836 H290")
text(300, 840, "request and tool calls", 12, 400, MUTED, "start")
line("M450,836 H490", "dash", GREY)
text(500, 840, "approvals and logs", 12, 400, MUTED, "start")
line("M630,836 H670", "dot", GREY)
text(680, 840, "sign-in", 12, 400, MUTED, "start")
text(PX - 25, 840, "* experimental Composio feature", 12, 400, MUTED, "start")
a("</svg>")
(Path(__file__).resolve().parent.parent / "docs/security-architecture.svg").write_text("\n".join(o) + "\n")
