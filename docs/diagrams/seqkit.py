"""시퀀스 다이어그램 공통 도구 — SVG 로 그리고 Chrome 으로 PNG 를 뽑는다.

- 글자 폭을 실제 폰트로 재서, 화살표 위 글은 항상 화살표 가운데에 놓는다.
- 글이 화살표보다 길면 단어 단위로 줄을 바꾼다 (괄호 · 중괄호 안에서는 끊지 않음).
- 글 뒤에 흰 바탕을 깔아 세로 점선이 글자를 가로지르지 않게 한다.

필요: google-chrome, Noto Sans CJK 폰트 (없으면 글자 폭을 어림셈한다)
"""
import re
import subprocess
import tempfile
from html import escape
from pathlib import Path

try:
    from PIL import ImageFont
except ImportError:  # pragma: no cover
    ImageFont = None

INK, SUB = '#22303a', '#68737d'
HOT = '#c2185b'
TONES = {
    'purple': ('#f0ecfa', '#c9bbe6', '#7a55c7'),
    'teal': ('#e6f3ef', '#a8d0c5', '#1f8a78'),
    'green': ('#eaf5ea', '#a9d3a9', '#2e7d32'),
    'orange': ('#fdf0e3', '#eecaa2', '#d9822b'),
    'blue': ('#e9effc', '#b3c4ee', '#2f63c7'),
    'pink': ('#fce8ef', '#f0b4c8', '#b0245a'),
    'gray': ('#eef1f4', '#c3ccd4', '#3d4a57'),
}

ICONS = {
    'screen': '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4M8 13v-3M12 13V8M16 13v-2"/>',
    'cube': '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
    'server': '<rect x="4" y="4" width="16" height="7" rx="2"/><rect x="4" y="13" width="16" height="7" rx="2"/><path d="M8 7.5h.01M8 16.5h.01"/>',
    'play': '<circle cx="12" cy="12" r="9"/><path d="M10 8.5l6 3.5-6 3.5z"/>',
    'eye': '<path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    'arm': '<path d="M4 21h9M8 21v-5l6-6-3-5"/><circle cx="8" cy="16" r="1.6"/><circle cx="14" cy="10" r="1.6"/><path d="M11 5l4-2M11 5l1.5 3.5"/>',
    'robot': '<rect x="5" y="8" width="14" height="9" rx="2"/><path d="M12 4v4M9 12h.01M15 12h.01"/><circle cx="8" cy="19" r="2"/><circle cx="16" cy="19" r="2"/>',
    'bot': '<rect x="6" y="4" width="12" height="9" rx="3"/><path d="M10 8.5h.01M14 8.5h.01M12 13v3M7 16h10M9 16v5M15 16v5M4 9v3M20 9v3"/>',
    'camera': '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
    'box': '<path d="M3 8h18v12H3zM3 8l3-4h12l3 4M10 12h4"/>',
    'user': '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    'operator': '<circle cx="10" cy="8" r="4"/><path d="M3 21a7 7 0 0 1 11-5.7"/><path d="M18 13l3 1.3v2.4c0 2-1.3 3.4-3 4.1-1.7-.7-3-2.1-3-4.1v-2.4z"/>',
    'elder': '<circle cx="11" cy="4.5" r="2"/><path d="M11 7.5l-2 5 3 2 1 6.5M9.5 12.5L7 21M11 8.5l3.5 3 2.5-1M17 10.5v10.5"/>',
    'stranger': '<circle cx="10" cy="8" r="4"/><path d="M3 21a7 7 0 0 1 12-4.8"/><path d="M17.5 13.2a2 2 0 1 1 2.6 1.9c-.6.2-1.1.6-1.1 1.3M19 19.5h.01"/>',
    'db': '<ellipse cx="12" cy="5.5" rx="7.5" ry="2.8"/><path d="M4.5 5.5v13c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8v-13M4.5 12c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8"/>',
    'route': '<circle cx="6" cy="19" r="2"/><circle cx="18" cy="5" r="2"/><path d="M8 19h8a3.5 3.5 0 0 0 0-7H8a3.5 3.5 0 0 1 0-7h8"/>',
    'nav': '<path d="M12 3l7 17-7-4-7 4z"/>',
    'chip': '<rect x="6" y="6" width="12" height="12" rx="1.5"/><rect x="9.5" y="9.5" width="5" height="5"/><path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>',
    'magnet': '<path d="M6 4v8a6 6 0 0 0 12 0V4h-4v8a2 2 0 0 1-4 0V4z"/><path d="M6 8h4M14 8h4"/>',
    'parking': '<rect x="4" y="3" width="16" height="18" rx="2.5"/><path d="M9.5 17V7.5h3.2a2.6 2.6 0 0 1 0 5.2H9.5"/>',
    'speaker': '<path d="M4 9.5h4l7-4.5v14l-7-4.5H4z"/><path d="M18 9a4 4 0 0 1 0 6"/>',
    'file': '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
    'router': '<rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 16.5h.01M11 16.5h.01M12 13V9M8 6.5a5.5 5.5 0 0 1 8 0M5.5 4a9 9 0 0 1 13 0"/>',
    'link': '<path d="M5 8h13l-3-3M19 16H6l3 3"/>',
    'scan': '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M4 12h16"/>',
    'face': '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><path d="M9 9.5v1M15 9.5v1M9 15a4 4 0 0 0 6 0"/>',
    'pill': '<path d="M10.5 20.5a5 5 0 0 1-7-7l6-6a5 5 0 0 1 7 7z"/><path d="M7 10l7 7"/>',
    'clipboard': '<rect x="5" y="4" width="14" height="17" rx="2"/><rect x="9" y="2.5" width="6" height="3.5" rx="1"/><path d="M9 11h.01M12 11h3M9 15h.01M12 15h3"/>',
    'csv': '<path d="M6 3h8l4 4v5M14 3v4h4"/><path d="M6 3v6"/><path d="M8 15.5a2 2 0 0 0-3.5 1.3v1.4A2 2 0 0 0 8 19.5M13 15.2c-.6-.5-3-.6-3 .9 0 1.6 3 1 3 2.6 0 1.4-2.4 1.2-3 .6M15 15l1.5 5 1.5-5"/>',
    'conveyor': '<path d="M4 8h13M13 4l4 4-4 4M4 16h13M13 12l4 4-4 4"/>',
    'tag': '<path d="M3 12V4a1 1 0 0 1 1-1h8l9 9-9 9z"/><circle cx="8" cy="8" r="1.6"/>',
    'forklift': '<path d="M3 17V11h4l2-4h4v10M13 11H7"/><circle cx="6" cy="18" r="2"/><circle cx="12" cy="18" r="2"/><path d="M17 4v14h4M17 14h3"/>',
    'grid': '<rect x="4" y="4" width="7" height="4" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="10" width="7" height="10" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    'trash': '<path d="M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11l4 5M14 11l-4 5"/>',
    'pusher': '<path d="M5 4v16M9 12h10M15 8l4 4-4 4"/>',
    'warehouse': '<path d="M3 21V9l9-6 9 6v12"/><rect x="8" y="13" width="8" height="8"/><path d="M12 13v8M8 17h8"/>',
    'chat': '<path d="M4 5h16v11H9l-5 4z"/>',
}


def _font(bold):
    if ImageFont is None:
        return None
    for path in ('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc' if bold else
                 '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
                 'C:/Windows/Fonts/malgunbd.ttf' if bold else 'C:/Windows/Fonts/malgun.ttf'):
        try:
            return ImageFont.truetype(path, 100, index=1 if path.endswith('.ttc') else 0)
        except OSError:
            continue
    return None


_FONTS = {}


def text_width(s, size, bold=False):
    f = _FONTS.setdefault(bold, _font(bold))
    if f is None:
        return sum((1.0 if ord(c) > 0x2000 else 0.56) for c in s) * size * (1.04 if bold else 1)
    return f.getlength(s) * size / 100


def wrap(s, size, bold, maxw):
    """단어 단위로 줄을 나눈다. 괄호 안 공백에서는 끊지 않는다."""
    if text_width(s, size, bold) <= maxw:
        return [s]
    depth, quoted, tokens, cur = 0, False, [], ''
    for c in s:
        cur += c
        depth += c in '([{“' and 1 or 0
        depth -= c in ')]}”' and 1 or 0
        quoted ^= c == '"'
        if c == ' ' and depth == 0 and not quoted:
            tokens.append(cur)
            cur = ''
    tokens.append(cur)
    if len(tokens) > 1 and re.fullmatch(r'\d+\. ', tokens[0]):
        tokens[:2] = [tokens[0] + tokens[1]]  # 번호는 첫 낱말과 붙여 둔다
    # 가장 고르게 두 줄로 나누는 지점을 찾는다 (세 줄 이상은 만들지 않는다)
    best = None
    for k in range(1, len(tokens)):
        a, b = ''.join(tokens[:k]).rstrip(), ''.join(tokens[k:]).strip()
        if b.startswith(('·', '→', '|', '—', ')', '}', ']', '=')) or a.endswith('='):
            continue  # 구분 기호는 앞줄 끝에 둔다
        score = max(text_width(a, size, bold), text_width(b, size, bold))
        if best is None or score < best[0]:
            best = (score, [a, b])
    return best[1] if best else [s]


class Svg:
    def __init__(self, width, height, bg='#ffffff'):
        self.w, self.h, self.bg = width, height, bg
        self.body = [f'<rect width="{width}" height="{height}" fill="{bg}"/>']

    def add(self, s):
        self.body.append(s)

    def text(self, x, y, s, size=16, color=INK, weight=400, anchor='start'):
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" '
                 f'text-anchor="{anchor}">{escape(s)}</text>')

    def rect(self, x, y, w, h, fill, stroke='none', r=14, sw=1.5):
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def icon(self, name, cx, cy, color, size=22):
        if name.startswith('txt:'):
            self.text(cx, cy + size * 0.34, name[4:], size * 0.9, color, 900, 'middle')
            return
        k = size / 24
        self.add(f'<g transform="translate({cx - size / 2},{cy - size / 2}) scale({k})" fill="none" stroke="{color}" '
                 f'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>')

    def label(self, x, y, lines, size, color, weight, anchor='middle'):
        """글 뒤에 흰 바탕을 깔고 쓴다. y 는 첫 줄의 글자 기준선."""
        bold = weight >= 600
        lh = size * 1.38
        for i, line in enumerate(lines):
            w = text_width(line, size, bold)
            left = x - w / 2 if anchor == 'middle' else (x - w if anchor == 'end' else x)
            self.rect(left - 6, y + i * lh - size * 1.02, w + 12, size * 1.36, self.bg, 'none', 4)
        for i, line in enumerate(lines):
            self.text(x, y + i * lh, line, size, color, weight, anchor)

    def render(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'font-family="Noto Sans CJK KR, Malgun Gothic, sans-serif">{"".join(self.body)}</svg>')


def save(svg, path, scale=1.3):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / 'p.html'
        page.write_text(f'<!doctype html><meta charset="utf-8"><body style="margin:0">{svg.render()}</body>', encoding='utf-8')
        subprocess.run(['google-chrome', '--headless=new', '--disable-gpu', '--hide-scrollbars', f'--user-data-dir={tmp}/u',
                        f'--force-device-scale-factor={scale}', f'--window-size={svg.w},{svg.h}', f'--screenshot={path}',
                        page.as_uri()], check=True, capture_output=True, timeout=120)
    print(path.name, path.stat().st_size // 1024, 'KB')


def msg(a, b, text, dashed=False, hot=False):
    return ('msg', a, b, text, dashed, hot)


def me(i, text):
    return ('self', i, text)


def note(i, j, text):
    return ('note', i, j, text)


def div(text):
    return ('div', text)


MSG_SIZE, SELF_SIZE, NOTE_SIZE = 14.5, 14, 14.5


def sequence(path, title, summary, actors, steps, spacing=210):
    """actors: (이름, 설명, tone, icon). steps: msg / me / note / div."""
    width = 120 + spacing * len(actors)
    xs = [60 + spacing * i + spacing / 2 for i in range(len(actors))]

    # 먼저 줄 수를 정해 높이를 계산한다
    plan, n = [], 0
    for st in steps:
        if st[0] == 'msg':
            _, a, b, text, dashed, hot = st
            n += 1
            bold = not dashed
            span = abs(xs[b] - xs[a]) - 28
            lines = wrap(f'{n}. {text}', MSG_SIZE, bold, max(span, 170))
            plan.append(('msg', st, lines, 46 + 20 * (len(lines) - 1) + 32))
        elif st[0] == 'self':
            plan.append(('self', st, None, 72))
        elif st[0] == 'note':
            _, i, j, text = st
            maxw = width - 28 - 40  # 상자는 그림 폭까지 넓힐 수 있다
            lines = wrap(text, NOTE_SIZE, True, maxw)
            plan.append(('note', st, lines, 72 + 20 * (len(lines) - 1)))
        else:
            plan.append(('div', st, None, 66))
    height = 268 + sum(p[3] for p in plan) + 40

    s = Svg(width, height)
    chip = text_width(title, 21, True) + 48
    s.rect(30, 28, chip, 52, '#e8f3e0', '#9cc47e', 14)
    s.text(30 + chip / 2, 62, title, 21, '#2f4a1c', 800, 'middle')
    s.text(chip + 56, 61, summary, 16, SUB)
    for x, (who, desc, tone, icon) in zip(xs, actors):
        bg, _, accent = TONES[tone]
        s.add(f'<line x1="{x}" y1="248" x2="{x}" y2="{height - 20}" stroke="#a9b1b9" stroke-width="1.5" stroke-dasharray="7 7"/>')
        bw = max(136, text_width(who, 15.5, True) + 28)
        s.rect(x - bw / 2, 108, bw, 106, bg, accent, 18, sw=2)
        s.icon(icon, x, 146, accent, 42)
        s.text(x, 196, who, 15.5, INK, 800, 'middle')
        if desc:
            s.text(x, 237, desc, 12.5, SUB, anchor='middle')

    y = 268
    for kind, st, lines, h in plan:
        if kind == 'msg':
            _, a, b, text, dashed, hot = st
            color = HOT if hot else INK
            y += 46 + 20 * (len(lines) - 1)
            right = b > a
            x1 = xs[a] + (8 if right else -8)
            tip = xs[b] - 8 if right else xs[b] + 8
            back = tip - 15 if right else tip + 15
            dash = ' stroke-dasharray="9 6"' if dashed else ''
            s.add(f'<line x1="{x1}" y1="{y}" x2="{back}" y2="{y}" stroke="{color}" stroke-width="2.2"{dash}/>')
            s.add(f'<path d="M{tip},{y} L{back},{y - 7} L{back},{y + 7} z" fill="{color}"/>')
            mid = (xs[a] + xs[b]) / 2
            half = max(text_width(l, MSG_SIZE, not dashed) for l in lines) / 2 + 8
            mid = min(max(mid, half + 4), width - half - 4)
            first = y - 12 - 20 * (len(lines) - 1)
            s.label(mid, first, lines, MSG_SIZE, color, 500 if dashed else 700)
            y += 32
        elif kind == 'self':
            _, i, text = st
            y += 20
            left = i == len(actors) - 1 or xs[i] + 60 + text_width(text, SELF_SIZE) > width - 16
            d = -1 if left else 1
            s.add(f'<path d="M{xs[i] + 8 * d},{y} h{40 * d} v32 h{-34 * d}" fill="none" stroke="#3d4a57" stroke-width="2"/>')
            tip = xs[i] + 8 * d
            s.add(f'<path d="M{tip},{y + 32} l{13 * d},-6 v12 z" fill="#3d4a57"/>')
            s.label(xs[i] + 60 * d, y + 21, [text], SELF_SIZE, '#3d4a57', 400, 'end' if left else 'start')
            y += 52
        elif kind == 'note':
            _, i, j, text = st
            y += 22
            tw = max(text_width(l, NOTE_SIZE, True) for l in lines)
            left, right = xs[i] - 60, xs[j] + 60
            if right - left < tw + 40:
                c = (left + right) / 2
                left, right = c - tw / 2 - 20, c + tw / 2 + 20
            left, right = max(left, 14), min(right, width - 14)
            hh = 40 + 20 * (len(lines) - 1)
            s.rect(left, y, right - left, hh, '#fff5e4', '#e0a23c', 10)
            for k, line in enumerate(lines):
                s.text((left + right) / 2, y + 26 + 20 * k, line, NOTE_SIZE, '#9a5a06', 700, 'middle')
            y += hh + 10
        else:
            _, text = st
            y += 30
            s.add(f'<line x1="30" y1="{y}" x2="{width - 30}" y2="{y}" stroke="#b9c1c9" stroke-width="1.5" stroke-dasharray="3 5"/>')
            w = text_width(text, 14, True) + 36
            s.rect(width / 2 - w / 2, y - 16, w, 32, '#3d4a57', 'none', 16)
            s.text(width / 2, y + 5, text, 14, '#ffffff', 700, 'middle')
            y += 36
    save(s, path)
