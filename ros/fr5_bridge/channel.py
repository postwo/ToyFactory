"""읽기 → 발행 한 줄기. 실패를 세고, 로그를 도배하지 않으며, 계속 실패하면 알린다."""
from readers import ReadError


class Channel:
    def __init__(self, name, reader, publish, log, max_failures=0, log_every=100):
        """max_failures 가 0 이면 계속 실패해도 포기하지 않는다."""
        self._name = name
        self._reader = reader
        self._publish = publish
        self._log = log
        self._max_failures = max_failures
        self._log_every = log_every
        self.failures = 0

    @property
    def dead(self):
        return self._max_failures > 0 and self.failures >= self._max_failures

    def tick(self):
        try:
            value = self._reader.read()
        except ReadError as error:
            self.failures += 1
            if self.failures == 1 or self.failures % self._log_every == 0:
                self._log.warn(f"{self._name} 읽기 실패 ({self.failures}회): {error}")
            return
        if self.failures:
            self._log.info(f"{self._name} 읽기 복구 (실패 {self.failures}회 뒤)")
            self.failures = 0
        self._publish(value)
