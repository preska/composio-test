"""Shared look of the architecture diagrams: colours, icons, connectors and labels.

Used by draw_architecture.py and draw_security_architecture.py. Call begin(), draw, then save().
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brand_icons import BRANDS

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
INK, MUTED, PANEL, ZONE, BOX, STEP = "#111827", "#4B5563", "#F3F4F6", "#8FB3D9", "#A3A3A3", "#107C10"
IDENT, LOGS = "#1D5FD1", "#7A7A7A"  # identity and approvals; audit events
GUARD = "#E8590C"  # guardrails
o: list[str] = []
a = o.append


def text(x, y, t, size=13, weight=400, fill=INK, anchor="middle"):
    t = t.replace("&", "&amp;").replace("<", "&lt;")
    a(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{t}</text>')


def line(d, kind="sync", both=False, end=True):
    """A connector: sync (solid), queued (dashed), ident (blue) or logs (grey, dotted)."""
    color = {"ident": IDENT, "logs": LOGS}.get(kind, INK)
    dash = {"queued": ' stroke-dasharray="9 5"', "logs": ' stroke-dasharray="2 5" stroke-linecap="round"'}.get(kind, "")
    ends = (f' marker-end="url(#{kind})"' if end else "") + (f' marker-start="url(#{kind})"' if both else "")
    a(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.8"{dash}{ends}/>')


def label(x, y, *lines, anchor="middle", fill=MUTED):
    for k, t in enumerate(lines):
        text(x, y + 18 * k, t, 15, 400, fill, anchor)


def panel(x, y, w, h, title):
    a(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{PANEL}"/>')
    text(x + w / 2, y + 27, title, 16, 600)


def badge(x, y, n):
    a(f'<circle cx="{x}" cy="{y}" r="15" fill="{STEP}"/>')
    text(x, y + 5, str(n), 14, 700, "#fff")


# ---------------------------------------------------------------- icons, about 48px, centred on (x, y)
def person(x, y):
    a(f'<path d="M{x - 26},{y + 27} a26,27 0 0 1 52,0 z" fill="url(#blue)"/><path d="M{x - 8},{y + 2} l8,15 l8,-15 z" fill="#fff"/>'
      f'<circle cx="{x}" cy="{y - 13}" r="14" fill="url(#cyan)"/>')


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


def verdict(x, y):
    a(f'<circle cx="{x - 14}" cy="{y}" r="15" fill="{STEP}"/><path d="M{x - 21},{y} l5,6 l9,-11" fill="none" stroke="#fff" stroke-width="3.4"/>'
      f'<circle cx="{x + 18}" cy="{y}" r="15" fill="#C2410C"/><path d="M{x + 12},{y - 6} l12,12 m0,-12 l-12,12" stroke="#fff" stroke-width="3.4"/>')


def ledger(x, y):
    a(f'<path d="M{x - 20},{y - 26} h28 l12,12 v40 h-40 z" fill="url(#blue)"/><path d="M{x + 8},{y - 26} v12 h12 z" fill="#8BE3FA"/>'
      f'<path d="M{x - 11},{y - 5} h22 M{x - 11},{y + 4} h22 M{x - 11},{y + 13} h14" stroke="#fff" stroke-width="3"/>')


def identity(x, y):
    a(f'<path d="M{x},{y - 28} L{x + 28},{y} L{x},{y + 28} L{x - 28},{y} z" fill="url(#cyan)"/>'
      f'<path d="M{x},{y - 28} L{x + 28},{y} L{x},{y + 28} z" fill="url(#navy)"/>'
      f'<circle cx="{x}" cy="{y - 5}" r="6" fill="#fff"/><path d="M{x - 10},{y + 12} a10,10 0 0 1 20,0 z" fill="#fff"/>')


def key(x, y, s=1.0):
    a(f'<g transform="translate({x},{y}) scale({s})"><circle cx="0" cy="-11" r="15" fill="url(#gold)"/><circle cx="0" cy="-15" r="4.5" fill="#fff"/>'
      f'<path d="M-5,2 h10 v22 l-5,5 l-5,-5 z" fill="url(#gold)"/><path d="M5,10 h6 M5,18 h6" stroke="#D98E04" stroke-width="4"/></g>')


def branch(x, y):
    a(f'<path d="M{x - 20},{y} H{x - 4} M{x - 4},{y} L{x + 16},{y - 17} M{x - 4},{y} H{x + 18} M{x - 4},{y} L{x + 16},{y + 17}" stroke="#0F62AE" stroke-width="4"/>'
      f'<circle cx="{x - 19}" cy="{y}" r="9" fill="url(#blue)"/>')
    for dy in (-18, 0, 18):
        a(f'<circle cx="{x + 19}" cy="{y + dy}" r="7" fill="url(#cyan)"/>')


def lens(x, y):
    a(f'<path d="M{x + 8},{y + 8} L{x + 22},{y + 22}" stroke="#5B6472" stroke-width="7" stroke-linecap="round"/>'
      f'<circle cx="{x - 4}" cy="{y - 4}" r="17" fill="#fff" stroke="url(#violet)" stroke-width="6"/>'
      f'<path d="M{x - 12},{y - 8} h16 M{x - 12},{y} h10" stroke="#5B3DB8" stroke-width="3"/>')


def steps(x, y):
    a(f'<path d="M{x - 18},{y - 15} H{x + 18} V{y + 15} H{x - 18}" fill="none" stroke="#5B3DB8" stroke-width="3.4"/>')
    for dx, dy in ((-18, -15), (18, -15), (18, 15), (-18, 15)):
        a(f'<rect x="{x + dx - 9}" y="{y + dy - 9}" width="18" height="18" rx="4" fill="url(#violet)"/>')


def server(x, y):
    for dy in (-15, 5):
        a(f'<rect x="{x - 26}" y="{y + dy - 4}" width="52" height="17" rx="3" fill="url(#navy)"/>'
          f'<circle cx="{x - 17}" cy="{y + dy + 4.5}" r="3" fill="#7FE0F8"/><path d="M{x - 6},{y + dy + 4.5} h24" stroke="#fff" stroke-width="3"/>')


def chart(x, y):
    for dx, h, g in ((-22, 20, "cyan"), (-6, 34, "blue"), (10, 46, "navy")):
        a(f'<rect x="{x + dx}" y="{y + 24 - h}" width="12" height="{h}" rx="2" fill="url(#{g})"/>')


def flask(x, y):
    a(f'<path d="M{x - 7},{y - 25} v18 L{x - 23},{y + 19} q-3,7 5,7 h36 q8,0 5,-7 L{x + 7},{y - 7} v-18 z" fill="url(#cyan)"/>'
      f'<path d="M{x - 15},{y + 7} h30 l7,14 q1,3 -3,3 h-38 q-4,0 -3,-3 z" fill="url(#navy)"/><path d="M{x - 11},{y - 25} h22" stroke="#5B6472" stroke-width="4"/>')


def gauge(x, y):
    a(f'<path d="M{x - 23},{y + 12} a23,23 0 0 1 46,0" fill="none" stroke="url(#blue)" stroke-width="9"/>'
      f'<path d="M{x},{y + 12} L{x + 13},{y - 7}" stroke="#C2410C" stroke-width="4.5" stroke-linecap="round"/><circle cx="{x}" cy="{y + 12}" r="5" fill="{INK}"/>')


def brand(name, x, y, size):
    vb, colour, d = BRANDS[name]
    a(f'<path transform="translate({x - size / 2},{y - size / 2}) scale({size / vb})" fill="{colour}" d="{d}"/>')


def node(x, y, icon, *name):
    """A component: its icon and name. The page around the diagram describes what it does."""
    icon(x, y)
    for k, t in enumerate(name):
        text(x, y + 50 + 19 * k, t, 16.5, 500)


def small(draw, s):
    return lambda x, y: (a(f'<g transform="translate({x},{y}) scale({s})">'), draw(0, 0), a("</g>"))


def box(x, y, w, h, fill, stroke, width=1.4, dash=""):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    a(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"{d}/>')


def dot(x, y, fill=INK):
    """Where one connector branches off another."""
    a(f'<circle cx="{x}" cy="{y}" r="3.5" fill="{fill}"/>')


def composio(x, y):
    """Composio's logo and name, from the logo's top-left corner."""
    a(f'<rect x="{x}" y="{y}" width="38" height="38" rx="8" fill="#0F0F0F"/>')
    brand("composio", x + 19, y + 19, 25)
    text(x + 46, y + 25, "Composio", 16.5, 700, INK, "start")


def guard(x, top, bottom, name):
    """A guardrail: a shaded band under a shield and its name. Draw it before the flows that cross it."""
    y = top - 63
    a(f'<path d="M{x},{y - 20} l17,6 v11 c0,12 -8,20 -17,24 c-9,-4 -17,-12 -17,-24 v-11 z" fill="{GUARD}"/>'
      f'<path d="M{x - 7},{y} l5,6 l10,-12" fill="none" stroke="#fff" stroke-width="3.2"/>')
    text(x, top - 25, name, 15, 600, GUARD)
    text(x, top - 8, "guardrails", 15, 600, GUARD)
    a(f'<rect x="{x - 10}" y="{top}" width="20" height="{bottom - top}" rx="4" fill="#FFE8D6" stroke="#F7B78A" stroke-width="1.2"/>')


def begin(w, h, top=0):
    a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h - top}" viewBox="0 {top} {w} {h - top}" font-family="{FONT}"><defs>')
    for gid, c1, c2 in (("cyan", "#5FDDF7", "#2BB3DC"), ("blue", "#2FA4E7", "#0F62AE"), ("navy", "#1F6FBF", "#0A3D7A"),
                        ("violet", "#9B7BEA", "#5B3DB8"), ("gold", "#FFD25A", "#EFA00B"), ("orange", "#F59E4B", "#D9641C")):
        a(f'<linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/></linearGradient>')
    for mid, c in (("sync", INK), ("queued", INK), ("ident", IDENT), ("logs", LOGS)):
        a(f'<marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
          f'<path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>')
    a(f'</defs><rect width="{w}" height="{h}" fill="#fff"/>')


def save(name):
    a("</svg>")
    (Path(__file__).resolve().parent.parent / "docs" / name).write_text("\n".join(o) + "\n")
