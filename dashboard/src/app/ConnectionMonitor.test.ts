import { describe, expect, it } from 'vitest';
import type { Timers } from '../shared/rosbridge';
import { ConnectionMonitor } from './ConnectionMonitor';

const manualTimers = () => {
  const tasks: Array<() => void> = [];
  const timers: Timers = {
    after: () => () => undefined,
    every: (_ms, task) => {
      tasks.push(task);
      return () => tasks.splice(tasks.indexOf(task), 1);
    },
  };
  return { timers, tick: () => tasks.forEach((task) => task()) };
};

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

describe('ConnectionMonitor', () => {
  it('처음에는 확인 중이고, 응답에 따라 연결·끊김으로 바뀐다', async () => {
    let aiUp = false;
    const { timers, tick } = manualTimers();
    const monitor = new ConnectionMonitor({ main: async () => ({}), ai: async () => { if (!aiUp) throw new Error('down'); } }, timers);

    expect(monitor.health.getSnapshot()).toEqual({ main: 'checking', ai: 'checking' });
    monitor.start();
    await flush();
    expect(monitor.health.getSnapshot()).toEqual({ main: 'up', ai: 'down' });

    aiUp = true;
    tick();
    await flush();
    expect(monitor.health.getSnapshot().ai).toBe('up');
    monitor.dispose();
  });

  it('앞 확인이 끝나지 않았으면 겹쳐 보내지 않는다', async () => {
    let calls = 0;
    let release: () => void = () => undefined;
    const pending = new Promise<void>((resolve) => { release = resolve; });
    const monitor = new ConnectionMonitor({ main: () => { calls += 1; return pending; }, ai: async () => ({}) }, manualTimers().timers);

    const first = monitor.check();
    await monitor.check();
    release();
    await first;
    expect(calls).toBe(1);
  });
});
