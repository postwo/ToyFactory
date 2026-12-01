"""키트박스와 꼬챙이의 순환 (시뮬레이터와 무관).

1번 꼬챙이에 키트의 과일을 모두 꽂으면, 남은 과일로 키트를 채워 2번 꼬챙이에 꽂는다 (1번은 꽂힌 채로 둔다).
마지막 꼬챙이까지 다 꽂으면 모두 비우고 처음부터 반복한다. 모형은 종류마다 하나라 한 바퀴 안에서는 겹치지 않는다.
"""


class KitCycle:
    def __init__(self, pieces, widths, cell_widths, n_skewers, tolerance=0.0005):
        self.pieces, self.widths, self.cell_widths = list(pieces), dict(widths), list(cell_widths)
        self.size, self.n_skewers, self.tolerance = len(self.cell_widths), int(n_skewers), tolerance
        assert self.size * self.n_skewers <= len(self.pieces), "과일 종류가 꼬챙이를 모두 채우기에 모자란다"
        self.cells = []                                      # 지금 키트의 칸 순서
        self.order = []                                      # 지금 키트에서 꺼내는 순서
        self.used = 0
        self.skewer = 0
        self.done = [[] for _ in range(self.n_skewers)]      # 이미 다 꽂은 꼬챙이의 과일(아래→위)

    @property
    def started(self):
        return bool(self.order)

    @property
    def target(self):
        return self.order[self.used]

    @property
    def stack(self):
        return self.order[:self.used]

    @property
    def other(self):
        """지금 꽂는 꼬챙이가 아닌 꼬챙이에 꽂혀 있는 과일."""
        return [n for k, names in enumerate(self.done) if k != self.skewer for n in names]

    def _draw(self, rng):
        """아직 안 꽂은 과일에서 칸 폭에 맞게 키트 하나를 뽑는다."""
        used = {n for names in self.done for n in names}
        pool = [n for n in self.pieces if n not in used]
        for _ in range(1000):
            cells = [pool[i] for i in rng.permutation(len(pool))[:self.size]]
            if all(self.widths[n] <= w + self.tolerance for n, w in zip(cells, self.cell_widths)):
                self.cells = cells
                self.order = [cells[i] for i in rng.permutation(self.size)]
                return
        raise RuntimeError(f"칸 폭에 맞는 조합이 없다: {pool}")

    def start(self, rng, skewer=0, used=0):
        """skewer 번 꼬챙이를 used 개 꽂은 상태에서 시작한다. 앞 번호 꼬챙이는 가득 채운다."""
        assert 0 <= skewer < self.n_skewers and 0 <= used < self.size
        self.done = [[] for _ in range(self.n_skewers)]
        for k in range(skewer):
            self._draw(rng)
            self.done[k] = list(self.order)
        self.skewer, self.used = skewer, used
        self._draw(rng)

    def advance(self, rng):
        """다음 과일로. 반환: 'piece'(같은 키트) | 'box'(다음 꼬챙이, 새 키트) | 'cycle'(모두 비우고 처음부터)."""
        self.used += 1
        if self.used < self.size:
            return "piece"
        self.done[self.skewer] = list(self.order)
        if self.skewer + 1 < self.n_skewers:
            self.skewer, self.used = self.skewer + 1, 0
            self._draw(rng)
            return "box"
        self.start(rng)
        return "cycle"
