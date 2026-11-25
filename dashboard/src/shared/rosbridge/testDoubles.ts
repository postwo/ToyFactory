import type { ChannelHandlers, MessageChannel } from './MessageChannel';
import type { Timers } from './Timers';

/** 테스트용 연결. 보낸 메시지를 모으고, 받은 것처럼 handlers 를 직접 부릅니다. */
export class FakeChannel implements MessageChannel {
  handlers!: ChannelHandlers;
  readonly sent: Array<Record<string, unknown>> = [];
  closed = false;

  open(handlers: ChannelHandlers): void {
    this.handlers = handlers;
  }
  send(text: string): void {
    this.sent.push(JSON.parse(text));
  }
  close(): void {
    this.closed = true;
  }

  /** 서버가 토픽 메시지를 보낸 것처럼 흉내 냅니다. */
  publish(topic: string, msg: unknown): void {
    this.handlers.onMessage(JSON.stringify({ op: 'publish', topic, msg }));
  }
}

/** 예약한 일을 직접 실행해 볼 수 있는 가짜 시계 */
export class FakeTimers implements Timers {
  readonly pending: Array<{ ms: number; task: () => void }> = [];
  after(ms: number, task: () => void): () => void {
    const entry = { ms, task };
    this.pending.push(entry);
    return () => this.pending.splice(this.pending.indexOf(entry), 1);
  }
  every(): () => void {
    return () => undefined;
  }
}
