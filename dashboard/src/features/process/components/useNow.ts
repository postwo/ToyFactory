import { useEffect, useState } from 'react';
import type { Clock } from '../../../shared/lib/clock';

/** active 인 동안 interval 마다 지금 시각을 새로 읽습니다. */
export function useNow(clock: Clock, active: boolean, intervalMs = 100): number {
  const [, setTick] = useState(0);
  useEffect(() => {
    if (!active) return undefined;
    const id = setInterval(() => setTick((tick) => tick + 1), intervalMs);
    return () => clearInterval(id);
  }, [active, intervalMs]);
  return clock.now();
}
