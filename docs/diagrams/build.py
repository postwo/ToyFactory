#!/usr/bin/env python3
"""README 의 구성도·시퀀스 다이어그램을 SVG 로 만들고 Chrome 으로 PNG 를 뽑는다.

    python3 docs/diagrams/build.py          # docs/images/*.png 를 다시 만든다 (google-chrome 필요)
"""
import subprocess
import tempfile
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / 'images'

INK, SUB, BG = '#22303a', '#68737d', '#faf7f2'
# 이름: (영역 배경, 테두리, 강조색)
TONES = {
    'purple': ('#f0ecfa', '#c9bbe6', '#7a55c7'),
    'teal': ('#e6f3ef', '#a8d0c5', '#1f8a78'),
    'orange': ('#fdf0e3', '#eecaa2', '#d9822b'),
    'blue': ('#e9effc', '#b3c4ee', '#3d6fd6'),
    'gray': ('#eef1f4', '#c3ccd4', '#56636f'),
}

ICONS = {
    'screen': '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4M8 13v-3M12 13V8M16 13v-2"/>',
    'cube': '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
    'mic': '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    'server': '<rect x="4" y="4" width="16" height="7" rx="2"/><rect x="4" y="13" width="16" height="7" rx="2"/><path d="M8 7.5h.01M8 16.5h.01"/>',
    'play': '<circle cx="12" cy="12" r="9"/><path d="M10 8.5l6 3.5-6 3.5z"/>',
    'eye': '<path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    'arm': '<path d="M4 21h9M8 21v-5l6-6-3-5"/><circle cx="8" cy="16" r="1.6"/><circle cx="14" cy="10" r="1.6"/><path d="M11 5l4-2M11 5l1.5 3.5"/>',
    'robot': '<rect x="5" y="8" width="14" height="9" rx="2"/><path d="M12 4v4M9 12h.01M15 12h.01"/><circle cx="8" cy="19" r="2"/><circle cx="16" cy="19" r="2"/>',
    'camera': '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
    'grip': '<path d="M12 3v6M7 9h10M7 9v6l3 4M17 9v6l-3 4"/>',
    'box': '<path d="M3 8h18v12H3zM3 8l3-4h12l3 4M10 12h4"/>',
    'card': '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 10h6M7 14h10"/>',
    'pin': '<path d="M12 21s7-6.2 7-11a7 7 0 0 0-14 0c0 4.8 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>',
    'stick': '<path d="M12 2v20M8 8h8M9 13h6M7 22h10"/>',
    'user': '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    'chat': '<path d="M4 5h16v11H9l-5 4z"/>',
    'code': '<path d="M9 7l-5 5 5 5M15 7l5 5-5 5"/>',
    'link': '<path d="M5 8h13l-3-3M19 16H6l3 3"/>',
}


class Svg:
    def __init__(self, width: int, height: int, bg: str = BG):
        self.w, self.h = width, height
        self.body = [f'<rect width="{width}" height="{height}" fill="{bg}"/>']
        self.labels = []          # 화살표 위에 그려야 하는 알약 라벨

    def add(self, s: str) -> None:
        self.body.append(s)

    def text(self, x, y, s, size=16, color=INK, weight=400, anchor='start', halo=False) -> None:
        extra = ' stroke="#fff" stroke-width="5" paint-order="stroke"' if halo else ''
        self.add(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
                 f'text-anchor="{anchor}"{extra}>{escape(s)}</text>')

    def rect(self, x, y, w, h, fill, stroke='none', r=14, shadow=False, sw=1.5) -> None:
        f = ' filter="url(#shadow)"' if shadow else ''
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{f}/>')

    def icon(self, name, cx, cy, color, size=22) -> None:
        k = size / 24
        self.add(f'<g transform="translate({cx - size / 2},{cy - size / 2}) scale({k})" fill="none" stroke="{color}" '
                 f'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>')

    def title(self, title, subtitle) -> None:
        self.add('<circle cx="66" cy="62" r="26" fill="#1f8a78"/>')
        self.icon('arm', 66, 62, '#fff', 30)
        self.text(106, 62, title, 32, weight=900)
        self.text(106, 90, subtitle, 16, SUB)

    def zone(self, x, y, w, h, tone, title, sub='', icon='server') -> None:
        bg, border, accent = TONES[tone]
        self.rect(x, y, w, h, bg, border, 22)
        self.add(f'<circle cx="{x + 40}" cy="{y + 34}" r="20" fill="{accent}"/>')
        self.icon(icon, x + 40, y + 34, '#fff', 22)
        self.text(x + 70, y + (32 if sub else 41), title, 20, weight=800)
        if sub:
            self.text(x + 70, y + 52, sub, 13.5, SUB)

    def card(self, x, y, w, title, sub, tone, icon, h=62) -> None:
        bg, _, accent = TONES[tone]
        self.rect(x, y, w, h, '#fff', 'none', 16, shadow=True)
        self.add(f'<circle cx="{x + 30}" cy="{y + h / 2}" r="17" fill="{bg}"/>')
        self.icon(icon, x + 30, y + h / 2, accent, 20)
        self.text(x + 56, y + h / 2 - 4, title, 15.5, weight=700)
        self.text(x + 56, y + h / 2 + 16, sub, 12.5, SUB)

    def arrow(self, points, tone, both=True, label='', at=None) -> None:
        color = TONES[tone][2]
        d = 'M' + ' L'.join(f'{x},{y}' for x, y in points)
        start = f' marker-start="url(#s-{tone})"' if both else ''
        self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="3" stroke-dasharray="9 6"'
                 f' marker-end="url(#e-{tone})"{start}/>')
        if not both:
            self.add(f'<circle cx="{points[0][0]}" cy="{points[0][1]}" r="5" fill="{color}"/>')
        if label:
            self.labels.append((at, label, color))

    def render(self) -> str:
        for (x, y), label, color in self.labels:
            width = sum(13.5 if ord(c) > 0x2000 else 8 for c in label) + 24
            self.rect(x - width / 2, y - 15, width, 30, '#fff', color, 15)
            self.text(x, y + 5, label, 13, color, 700, 'middle')
        markers = ''.join(
            f'<marker id="e-{n}" markerWidth="14" markerHeight="14" refX="11" refY="7" markerUnits="userSpaceOnUse" orient="auto">'
            f'<path d="M0,0 L12,7 L0,14 z" fill="{t[2]}"/></marker>'
            f'<marker id="s-{n}" markerWidth="14" markerHeight="14" refX="1" refY="7" markerUnits="userSpaceOnUse" orient="auto">'
            f'<path d="M12,0 L0,7 L12,14 z" fill="{t[2]}"/></marker>' for n, t in TONES.items())
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'font-family="Noto Sans CJK KR, sans-serif"><defs>{markers}<filter id="shadow" x="-10%" y="-20%" width="120%" '
                f'height="150%"><feDropShadow dx="0" dy="3" stdDeviation="5" flood-opacity="0.09"/></filter></defs>'
                f'{"".join(self.body)}</svg>')


def save(svg: Svg, name: str, scale: float = 1.5) -> None:
    path = OUT / f'{name}.png'
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / 'p.html'
        page.write_text(f'<!doctype html><meta charset="utf-8"><body style="margin:0">{svg.render()}</body>', encoding='utf-8')
        subprocess.run(['google-chrome', '--headless=new', '--disable-gpu', '--hide-scrollbars', f'--user-data-dir={tmp}/u',
                        f'--force-device-scale-factor={scale}', f'--window-size={svg.w},{svg.h}', f'--screenshot={path}',
                        page.as_uri()], check=True, capture_output=True, timeout=90)
    print(path.name, path.stat().st_size // 1024, 'KB')


def hardware() -> None:
    s = Svg(1600, 1060)
    s.title('하드웨어 아키텍처', 'ToyFactory · 관제 화면 ↔ 제어 PC ↔ 작업 셀(FR5 · LIMO)')

    s.zone(40, 120, 1520, 160, 'purple', '작업자 · 관리자', icon='user')
    s.card(300, 190, 330, '관제 대시보드', '브라우저 · 공정 · 영상 · 정지', 'purple', 'screen')
    s.card(660, 190, 300, '마이크 · 스피커', '토톡 음성 대화', 'purple', 'mic')
    s.card(1180, 190, 330, 'Unity 디지털트윈', 'FR5 · LIMO 상태를 따라 움직임', 'purple', 'cube')

    s.zone(40, 370, 1520, 240, 'teal', '제어 PC', 'Ubuntu 22.04 · ROS 2 Humble')
    s.card(90, 450, 320, '메인 서버', 'FastAPI + rclpy · 두 도메인 연결', 'teal', 'server')
    s.card(450, 450, 320, '공정 실행기', '시작 버튼 → 작업 스크립트 실행', 'teal', 'play')
    s.card(810, 450, 320, '인식', '카드 · 과일(YOLO + 색) · 웹캠', 'teal', 'eye')
    s.card(1170, 450, 340, '통신 브리지', 'rosbridge 9090 · ROS-TCP 10000', 'teal', 'link')
    s.card(450, 530, 320, 'AI 서버', '음성 인식 · 합성 · 원인 분석', 'teal', 'chat')
    s.card(810, 530, 320, '로봇팔 도구', 'C++ · Fairino SDK', 'teal', 'code')

    s.zone(40, 700, 1520, 330, 'orange', '작업 셀', icon='box')
    for x, w, title, sub, icon in [(80, 420, 'LIMO', 'Wi-Fi · ROS_DOMAIN_ID 0', 'robot'),
                                   (560, 600, 'FR5 로봇팔', '유선 LAN · USB', 'arm'),
                                   (1220, 300, '작업대', '고정 배치', 'box')]:
        s.rect(x, 780, w, 230, '#fffaf5', TONES['orange'][1], 18)
        s.icon(icon, x + 32, 812, TONES['orange'][2], 28)
        s.text(x + 58, 814, title, 18, weight=800)
        s.text(x + 58, 834, sub, 13, SUB)
    s.card(100, 856, 380, 'AgileX LIMO', '라인 주행 · 배송지 왕복', 'orange', 'robot')
    s.card(100, 932, 380, '전방 카메라', '라인 · ArUco 마커 인식', 'orange', 'camera')
    s.card(580, 856, 270, 'FAIRINO FR5', '6축 매니퓰레이터', 'orange', 'arm')
    s.card(870, 856, 270, 'PGEA-100-40', '전동 그리퍼', 'orange', 'grip')
    s.card(580, 932, 270, 'RealSense D435', '손목 · 카드 · 과일 위치', 'orange', 'camera')
    s.card(870, 932, 270, '웹캠', '꼬챙이 정렬 확인', 'orange', 'camera')
    s.card(1240, 848, 260, '작업박스 · 카드', '과일 모형 10종', 'orange', 'card', 48)
    s.card(1240, 902, 260, '꼬챙이 2개', '조립 위치', 'orange', 'stick', 48)
    s.card(1240, 956, 260, 'ArUco 마커', '정차 위치', 'orange', 'pin', 48)

    s.arrow([(465, 256), (465, 366)], 'blue', label='WebSocket · REST', at=(465, 320))
    s.arrow([(810, 256), (810, 366)], 'blue', label='USB · 음성', at=(810, 320))
    s.arrow([(1345, 256), (1345, 446)], 'purple', label='ROS-TCP', at=(1345, 320))
    s.arrow([(250, 614), (250, 776)], 'teal', label='Wi-Fi · ROS 2', at=(250, 655))
    s.arrow([(700, 614), (700, 776)], 'orange', label='TCP · 관절 명령', at=(700, 655))
    s.arrow([(1010, 776), (1010, 614)], 'gray', both=False, label='USB · 영상', at=(1010, 655))
    save(s, 'hardware_architecture')


def software() -> None:
    s = Svg(1680, 1160)
    s.title('소프트웨어 아키텍처', 'ToyFactory · 화면 · 제어 PC 프로그램 · LIMO 노드와 통신 경로')

    s.zone(40, 120, 1600, 190, 'purple', '화면 · AI', icon='screen')
    s.card(90, 210, 440, 'React 관제 대시보드', '공정 · 영상 · 기록 재현 · 토톡 · 원인 분석', 'purple', 'screen')
    s.card(660, 210, 380, 'AI 서버', '음성 인식 · 해석 · 합성 · Ollama 분석', 'purple', 'chat')
    s.card(1210, 210, 380, 'Unity 디지털트윈', '작업 셀 · FR5 · LIMO 모형', 'purple', 'cube')
    s.arrow([(534, 241), (656, 241)], 'purple', label='REST', at=(595, 241))

    s.rect(170, 370, 1470, 70, TONES['blue'][0], TONES['blue'][1], 35)
    s.icon('link', 212, 405, TONES['blue'][2], 28)
    s.text(242, 412, 'ROS 2 토픽 (도메인 1)', 19, TONES['blue'][2], 800)
    s.text(1600, 411, '/operator_command · /state_event · /emergency_stop · /skewer/*', 15, SUB, anchor='end')

    s.arrow([(310, 276), (310, 366)], 'blue', label='rosbridge 9090', at=(310, 338))
    s.arrow([(1400, 366), (1400, 276)], 'blue', label='ROS-TCP 10000', at=(1400, 338))
    s.arrow([(105, 276), (105, 496)], 'teal', label='REST 8000', at=(105, 338))

    columns = [
        (40, '메인 서버', 'glr_main_server', 'server', 'teal', [
            ('REST API', '비상정지 · 순서 변경 · 주문', 'code'),
            ('주문 상태 머신', '단계 · 진행 사건 발행', 'play'),
            ('skewer_relay', '팔 ↔ LIMO 순서 중계 · 인터록', 'link'),
            ('LIMO 상태 추정', '출발 · 정차 · 복귀 판정', 'robot')]),
        (450, '인식', 'ros/vision · glr_card_reader', 'eye', 'teal', [
            ('card_reader', '카드의 과일 순서', 'card'),
            ('과일 인식', 'YOLO 모양 + 색 판정', 'eye'),
            ('손-눈 좌표 변환', '화면 → 로봇 좌표', 'pin'),
            ('webcam_view', '꼬챙이 정렬 · 밀림 감시', 'camera')]),
        (860, '공정 실행', 'ros/vision/kitting', 'play', 'teal', [
            ('process_launcher', '[시작] · [재개] 를 받아 실행', 'play'),
            ('kitting_skewer', '라운드 1 · 2 전체 흐름', 'code'),
            ('run_kitting', '카드 읽기 · 과일 5개 담기', 'box'),
            ('skewer_run', '과일 집기 · 꼬챙이 꿰기', 'stick')]),
        (1270, '로봇팔', 'ros/manipulator · vision/kitting', 'arm', 'teal', [
            ('이동 · 그리퍼 도구', 'C++ · 자세 · 집기 · 놓기', 'grip'),
            ('fr5_server', 'FR5 접속 유지', 'server'),
            ('fr5_bridge', '관절값 → Unity', 'cube'),
            ('estop · pause', '정지 요청 감시', 'user')]),
    ]
    for x, title, sub, icon, tone, cards in columns:
        s.zone(x, 500, 370, 390, tone, title, sub, icon)
        for i, (name, desc, ic) in enumerate(cards):
            s.card(x + 18, 576 + i * 76, 334, name, desc, tone, ic)
    for x in (225, 635, 1045, 1455):
        s.arrow([(x, 444), (x, 496)], 'blue')
    s.arrow([(822, 700), (856, 700)], 'gray', both=False)
    s.arrow([(1232, 700), (1266, 700)], 'orange', both=False)
    s.zone(40, 950, 1190, 180, 'orange', 'LIMO', 'ROS_DOMAIN_ID 0 · C++', 'robot')
    s.card(70, 1040, 350, 'limo_state_machine', '출발 · 정지 · 후진 복귀', 'orange', 'robot')
    s.card(450, 1040, 350, 'limo_line_tracer', '라인 검출 + PID 조향', 'orange', 'code')
    s.card(830, 1040, 370, 'limo_station', 'ArUco 마커로 정차 위치 추정', 'orange', 'pin')
    s.arrow([(225, 894), (225, 946)], 'orange', label='도메인 0', at=(225, 920))

    s.text(1270, 1000, '대시보드의 [시작] 은 /operator_command 로 퍼지고,', 15, SUB)
    s.text(1270, 1026, '공정 실행기와 메인 서버가 각각 받습니다.', 15, SUB)
    s.text(1270, 1052, '팔은 공정 실행 쪽이, LIMO 는 메인 서버가 움직입니다.', 15, SUB)
    save(s, 'software_architecture')


def sequence(name, title, summary, actors, steps, spacing=210) -> None:
    """actors: (이름, 설명, tone, icon). steps: ('msg', from, to, 글, 점선, 강조) | ('self', i, 글) | ('note', i, j, 글)."""
    width = 120 + spacing * len(actors)
    height = 300 + sum(78 if k[0] == 'msg' else 72 for k in steps) + 30
    s = Svg(width, height, '#ffffff')
    chip = len(title) * 16 + 50
    s.rect(30, 28, chip, 52, '#e8f3e0', '#9cc47e', 14)
    s.text(30 + chip / 2, 62, title, 21, '#2f4a1c', 800, 'middle')
    s.text(chip + 56, 61, summary, 16, SUB)
    xs = [60 + spacing * i + spacing / 2 for i in range(len(actors))]
    for x, (who, desc, tone, icon) in zip(xs, actors):
        bg, _, accent = TONES[tone]
        s.add(f'<line x1="{x}" y1="248" x2="{x}" y2="{height - 20}" stroke="#a9b1b9" stroke-width="1.5" stroke-dasharray="7 7"/>')
        s.rect(x - 68, 108, 136, 106, bg, accent, 18, sw=2)
        s.icon(icon, x, 146, accent, 42)
        s.text(x, 196, who, 15.5, weight=800, anchor='middle')
        s.text(x, 237, desc, 12.5, SUB, anchor='middle')
    y, n = 268, 0
    for step in steps:
        if step[0] == 'msg':
            _, a, b, text, dashed, hot = step
            n += 1
            color = '#c2185b' if hot else INK
            y += 46
            end = xs[b] - 10 if b > a else xs[b] + 10
            dash = ' stroke-dasharray="9 6"' if dashed else ''
            s.add(f'<line x1="{xs[a] + (8 if b > a else -8)}" y1="{y}" x2="{end}" y2="{y}" stroke="{color}" stroke-width="2.2"{dash}/>')
            tip = xs[b] - 8 if b > a else xs[b] + 8
            back = tip - 15 if b > a else tip + 15
            s.add(f'<path d="M{tip},{y} L{back},{y - 7} L{back},{y + 7} z" fill="{color}"/>')
            mid = (xs[a] + xs[b]) / 2
            mid = min(max(mid, len(text) * 5.5), width - len(text) * 5.5)
            s.text(mid, y - 11, f'{n}. {text}', 14.5, color, 500 if dashed else 700, 'middle', halo=True)
            y += 32
        elif step[0] == 'self':
            _, i, text = step
            y += 20
            left = i >= len(actors) - 2
            d = -1 if left else 1
            s.add(f'<path d="M{xs[i] + 8 * d},{y} h{40 * d} v32 h{-34 * d}" fill="none" stroke="#3d4a57" stroke-width="2"/>')
            tip = xs[i] + 8 * d
            s.add(f'<path d="M{tip},{y + 32} l{13 * d},-6 v12 z" fill="#3d4a57"/>')
            s.text(xs[i] + 58 * d, y + 21, text, 14, '#3d4a57', anchor='end' if left else 'start', halo=True)
            y += 52
        else:
            _, i, j, text = step
            y += 22
            left, right = xs[i] - 60, xs[j] + 60
            s.rect(left, y, right - left, 40, '#fff5e4', '#e0a23c', 10)
            s.text((left + right) / 2, y + 26, text, 14.5, '#9a5a06', 700, 'middle')
            y += 50
    save(s, f'sequence/{name}', 1.3)


def msg(a, b, text, dashed=False, hot=False):
    return ('msg', a, b, text, dashed, hot)


def sequences() -> None:
    (OUT / 'sequence').mkdir(parents=True, exist_ok=True)
    sequence('scenario1_kitting', 'Scenario 1. 시작과 키팅', '[시작] → 카드 읽기 → 과일 5개를 키트박스에 담기', [
        ('작업자', '', 'purple', 'user'), ('대시보드', 'React', 'purple', 'screen'), ('메인 서버', 'glr_main_server', 'teal', 'server'),
        ('공정 실행기', 'process_launcher', 'teal', 'play'), ('키팅', 'run_kitting', 'teal', 'box'),
        ('인식', 'card_reader · YOLO', 'blue', 'eye'), ('로봇팔', 'FR5 · 그리퍼', 'orange', 'arm')], [
        msg(0, 1, '[시작] 누름'),
        msg(1, 3, '/operator_command START', hot=True),
        ('note', 2, 3, '메인 서버도 같은 명령을 받음'),
        msg(3, 4, 'kitting_skewer → run_kitting 실행'),
        msg(4, 1, '/state_event OPERATOR_START', True),
        msg(4, 6, '카드 자세로 이동'),
        msg(4, 5, '/perception/read_card'),
        msg(5, 4, '꼬치 2개의 과일 순서', True),
        msg(4, 5, '작업박스에서 과일 찾기'),
        msg(5, 4, '종류 · 위치 · 방향', True),
        msg(4, 6, '집어서 키트박스 칸에 넣기', hot=True),
        msg(4, 1, 'ITEM_PACKED (과일, 칸)', True),
        ('note', 4, 6, '과일 5개를 반복 · 실패하면 그 자리에서 멈추고 RUN_STOPPED'),
        msg(4, 2, '/kitting/kitbox_complete'),
    ])
    sequence('scenario2_transport', 'Scenario 2. LIMO 운반', '팔이 비킨 것을 확인한 뒤에만 LIMO 가 출발', [
        ('로봇팔', 'FR5', 'orange', 'arm'), ('공정 실행', 'kitting_skewer', 'teal', 'play'), ('메인 서버', 'skewer_relay', 'teal', 'server'),
        ('LIMO', 'limo_state_machine', 'orange', 'robot'), ('대시보드', 'React', 'purple', 'screen')], [
        msg(1, 0, '벽을 돌아 길 밖으로 이동'),
        msg(1, 2, '/skewer/arm_clear {kitting}', hot=True),
        ('self', 2, '비상정지 · LIMO 대기 상태 확인'),
        msg(2, 3, '출발 (도메인 0)', hot=True),
        msg(2, 4, '/state_event DRIVING', True),
        ('self', 3, '라인 주행 · ArUco 마커 앞 정차'),
        msg(3, 2, '정차 확인', True),
        msg(2, 4, '/state_event ARRIVED', True),
        msg(2, 1, '/skewer/start', hot=True),
        ('note', 1, 3, 'arm_clear 를 못 받으면 LIMO 는 출발하지 않음'),
    ], 250)
    sequence('scenario3_skewer', 'Scenario 3. 꼬챙이 꿰기와 복귀', 'LIMO 위 과일을 카드 순서대로 꿰고 돌려보내기', [
        ('공정 실행', 'skewer_run 외', 'teal', 'play'), ('손목 카메라', 'D435', 'blue', 'camera'), ('웹캠', '정렬 · 감시', 'blue', 'eye'),
        ('로봇팔', 'FR5 · 그리퍼', 'orange', 'arm'), ('메인 서버', 'skewer_relay', 'teal', 'server'),
        ('LIMO', '', 'orange', 'robot'), ('대시보드', 'React', 'purple', 'screen')], [
        msg(0, 1, 'LIMO 위 과일 찾기'),
        msg(1, 0, '과일 위치 · 구멍 방향', True),
        msg(0, 3, '집어서 꼬챙이 위로'),
        msg(0, 2, '구멍과 꼬챙이 위치 확인'),
        msg(2, 0, '화면 오차', True),
        msg(0, 3, '보정 후 단계 하강 · 놓기', hot=True),
        msg(0, 6, '/state_event ITEM_SKEWERED', True),
        ('note', 0, 3, '과일 5개를 반복 · 막대가 밀리면 그 자리에서 멈춤'),
        msg(0, 4, '/skewer/arm_clear {skewer}', hot=True),
        msg(4, 5, '후진 복귀', hot=True),
        msg(5, 4, '출발선 도착', True),
        msg(4, 0, '/skewer/limo_home', True),
        msg(0, 6, '2라운드까지 끝나면 DONE', True),
    ])
    sequence('scenario4_stop', 'Scenario 4. 일시정지와 비상정지', '일시정지는 이어서 진행 · 비상정지는 원인 확인 후 리셋', [
        ('작업자', '', 'purple', 'user'), ('대시보드', 'React', 'purple', 'screen'), ('메인 서버', 'glr_main_server', 'teal', 'server'),
        ('공정 실행', '팔 작업 스크립트', 'teal', 'play'), ('로봇팔', 'FR5', 'orange', 'arm'), ('LIMO', '', 'orange', 'robot')], [
        msg(0, 1, '“정지” (토톡 음성)'),
        msg(1, 3, '/operator_command PAUSE'),
        ('self', 3, '팔을 세우고 대기'),
        msg(0, 1, '“재개” (토톡 음성)'),
        msg(1, 3, '/operator_command RESUME'),
        msg(3, 4, '멈춘 단계부터 계속', True),
        msg(0, 1, '[비상 정지]', hot=True),
        msg(1, 2, 'POST /emergency_stop', hot=True),
        msg(2, 3, '/emergency_stop (래치)', hot=True),
        msg(3, 4, '움직이는 동작 정지', hot=True),
        msg(2, 5, '정지 (도메인 0)', hot=True),
        msg(0, 1, '[원인 확인 후 리셋]'),
        msg(1, 2, 'POST /reset'),
        ('note', 1, 4, '소프트웨어 정지입니다. 물리 비상정지 버튼이 우선합니다'),
    ], 230)


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    hardware()
    software()
    sequences()
