"""추가 보상 계산 (시뮬레이터와 무관한 수식만). 값은 env_rules.yaml 의 reward."""
import numpy as np


class ShapingReward:
    def __init__(self, cfg):
        self.upright_weight = float(cfg["upright_weight"])
        self.upright_min_lift = float(cfg["upright_min_lift"])
        self.center_weight = float(cfg["center_weight"])
        self.center_sharpness = float(cfg["center_sharpness"])
        self.force_free = float(cfg["force_free"])
        self.force_per_newton = float(cfg["force_per_newton"])
        self.force_penalty_cap = float(cfg["force_penalty_cap"])

    @property
    def extra_per_step(self):
        """한 스텝에 더 받을 수 있는 최대 가점. 성공 보너스를 이만큼 키워야 정책이 성공을 미루지 않는다."""
        return self.upright_weight + self.center_weight

    def upright(self, axis_z, lift_ratio):
        """누운 과일을 든 상태의 가점. axis_z = 구멍 방향 단위 벡터의 z 성분 (1 = 수직)."""
        if lift_ratio < self.upright_min_lift:
            return 0.0
        return self.upright_weight * float(np.clip(abs(axis_z), 0.0, 1.0))

    def centering(self, offset):
        """offset = 그리퍼 축에서 과일 중심이 벗어난 거리 (m)."""
        return self.center_weight * float(1.0 - np.tanh(self.center_sharpness * max(offset, 0.0)))

    def force_penalty(self, force):
        """force = 꽂는 막대를 누른 힘 (N). 닿지 않았으면 None 또는 0. 빼야 할 값(0 이상)을 돌려준다."""
        over = max((force or 0.0) - self.force_free, 0.0)
        return min(over * self.force_per_newton, self.force_penalty_cap)


class EventReward:
    """파지·삽입에서 한 번씩 일어나는 일에 주는 상과 벌 (REWARD_SCALE 곱하기 전). 값은 env_rules.yaml 의 events.

    good_lift   바르게(중심에서 offset_ok 이내) 잡아 lift_height 이상 들어 올림 (+, 한 번)
    bad_lift    들어 올렸지만 치우치게 잡음 (-, 한 번)
    miss_grasp  손가락을 닫았는데 miss_wait 스텝 안에 못 잡음 (-, miss_max 번까지)
    drop        잡았던 과일을 꼬챙이 위가 아닌 곳에서 놓침 (-, 한 번)
    insert      막대 끝이 밑구멍으로 insert_depth 이상 들어감 (+, 한 번)
    miss_rod    밑구멍을 못 맞춘 채 과일 아랫면이 막대 끝 높이까지 내려옴 (-, miss_rod_max 번까지)
    fail        성공하지 못하고 에피소드가 끝남 (-)
    """

    def __init__(self, cfg):
        self.cfg = {k: float(v) for k, v in cfg.items()}
        self.reset()

    def reset(self):
        self.lifted = self.dropped = self.inserted = self._held = self._closed = self._at_rod = False
        self.misses = self.rod_misses = self._wait = 0

    def update(self, *, closing, grasped, lift, offset, bottom_below_tip, hole_dist, hole_upright, ended_without_success):
        """한 스텝의 상태로 (보상, 일어난 일 목록) 을 돌려준다.
        lift: 처음 높이에서 올라온 거리, offset: 그리퍼 축에서 과일 중심까지, bottom_below_tip: 막대 끝 - 과일 아랫면 (양수면 끝보다 아래),
        hole_dist: 밑구멍 중심과 막대 중심의 수평 거리, hole_upright: 구멍이 거의 수직인가. 길이는 모두 m."""
        c, total, events = self.cfg, 0.0, []

        def give(name, value):
            nonlocal total
            total += value
            events.append(name)

        if closing and not self._closed:
            self._wait = int(c["miss_wait"])
        self._closed = bool(closing)
        if grasped:
            self._wait = 0
        elif self._wait:
            self._wait -= 1
            if self._wait == 0 and self.misses < c["miss_max"]:
                self.misses += 1
                give("miss_grasp", -c["miss_grasp"])
        if grasped and not self.lifted and lift >= c["lift_height"]:
            self.lifted = True
            if offset <= c["offset_ok"]:
                give("good_lift", c["good_lift"] * (1.0 - 0.5 * offset / c["offset_ok"]))
            else:
                give("bad_lift", -c["bad_lift"])
        on_rod = hole_upright and hole_dist <= c["hole_tol"] and bottom_below_tip > 0
        if self._held and not grasped and self.lifted and not on_rod and not self.inserted and not self.dropped:
            self.dropped = True
            give("drop", -c["drop"])
        self._held = bool(grasped)
        if self.lifted and not self.inserted and hole_upright and hole_dist <= c["hole_tol"] and bottom_below_tip >= c["insert_depth"]:
            self.inserted = True
            give("insert", c["insert"])
        at_rod = self.lifted and not self.inserted and -0.002 <= bottom_below_tip and c["hole_tol"] < hole_dist <= c["rod_near"]
        if at_rod and not self._at_rod and self.rod_misses < c["miss_rod_max"]:
            self.rod_misses += 1
            give("miss_rod", -c["miss_rod"])
        self._at_rod = bool(at_rod)
        if ended_without_success:
            give("fail", -c["fail"])
        return total, events
