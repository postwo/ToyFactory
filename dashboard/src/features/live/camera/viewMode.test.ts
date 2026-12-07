import { describe, expect, it } from 'vitest';
import { RosbridgeClient } from '../../../shared/rosbridge/RosbridgeClient';
import { FakeChannel, FakeTimers } from '../../../shared/rosbridge/testDoubles';
import { ViewModeControl } from './ViewModeControl';

function open() {
  const channel = new FakeChannel();
  const client = new RosbridgeClient(() => channel, 1000, new FakeTimers());
  const control = new ViewModeControl(client);
  client.start();
  channel.handlers.onOpen();
  return { channel, control };
}

describe('ViewModeControl', () => {
  it('누른 모드를 보내지만, 알려 오기 전에는 표시를 바꾸지 않는다', () => {
    const { channel, control } = open();
    control.select('2');
    expect(channel.sent).toContainEqual({ op: 'publish', topic: '/kitting/workbox_view/mode', msg: { data: '2' } });
    expect(control.current.getSnapshot()).toBeNull();
  });

  it('알려 온 지금 모드를 보관하고, 모르는 값은 버린다', () => {
    const { channel, control } = open();
    channel.publish('/kitting/workbox_view/mode_state', { data: '3' });
    channel.publish('/kitting/workbox_view/mode_state', { data: 'q' });
    expect(control.current.getSnapshot()).toBe('3');
  });
});
