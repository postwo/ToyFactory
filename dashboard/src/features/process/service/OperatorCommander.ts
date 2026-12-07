import { Store } from '../../../shared/lib/Store';
import { browserTimers, type Timers, type TopicSink } from '../../../shared/rosbridge';
import type { EventCode, OperatorCommand } from '../domain/events';
import type { ProcessStore } from './ProcessStore';

/** waiting 요청 중 · timeout 응답 없음 · unsent 연결이 없어 못 보냄 */
export type CommandStatus =
  | { readonly kind: 'idle' }
  | { readonly kind: 'waiting' | 'timeout' | 'unsent'; readonly command: OperatorCommand };

const IDLE: CommandStatus = { kind: 'idle' };

/** 로봇이 이 사건을 보내면 명령이 받아들여진 것으로 봅니다. 회수 확인은 응답 사건이 없습니다. */
export const CONFIRMED_BY: Readonly<Record<Exclude<OperatorCommand, 'ACK_COLLECTED'>, readonly EventCode[]>> = {
  // 실행이 준비 중에 멈춰도 시작 요청에 대한 답입니다.
  START: ['OPERATOR_START', 'RUN_STOPPED'],
  PAUSE: ['OPERATOR_PAUSE'],
  RESUME: ['OPERATOR_RESUME'],
  ACK_PACK_CHECK: ['PACKING', 'PACK_OK', 'LOADED'],
  ACK_MATCH: ['MATCH_OK', 'MATCH_FAIL', 'SKEWERING'],
};

/** /operator_command 를 보내고, /state_event 로 확인될 때까지 '요청 중' 을 유지합니다. */
export class OperatorCommander {
  static readonly MESSAGE_TYPE = 'std_msgs/String';

  readonly status = new Store<CommandStatus>(IDLE);

  private cancelTimeout: (() => void) | null = null;
  private readonly stopListening: () => void;

  constructor(
    private readonly sink: TopicSink,
    private readonly topic: string,
    private readonly process: ProcessStore,
    private readonly timeoutMs: number,
    private readonly timers: Timers = browserTimers,
  ) {
    sink.advertise(topic, OperatorCommander.MESSAGE_TYPE);
    this.stopListening = process.onEvent((event) => this.confirm(event.code));
  }

  send(command: OperatorCommand): void {
    const current = this.status.getSnapshot();
    // 같은 버튼을 연달아 눌러도 한 번만 보냅니다.
    if (current.kind === 'waiting' && current.command === command) return;

    this.clearTimer();
    if (!this.sink.publish(this.topic, { data: command })) {
      this.status.set({ kind: 'unsent', command });
      return;
    }
    if (command === 'ACK_COLLECTED') {
      this.status.set(IDLE);
      this.process.collected();
      return;
    }
    this.status.set({ kind: 'waiting', command });
    this.cancelTimeout = this.timers.after(this.timeoutMs, () => this.status.set({ kind: 'timeout', command }));
  }

  /** 팔을 scan_kitbox_r 로 보냅니다. 응답 사건을 기다리지 않고, 못 보내면 false. */
  moveToScanKitbox(): boolean {
    return this.sink.publish(this.topic, { data: 'GOTO_SCAN_KITBOX' });
  }

  /** 멈춘 키팅을 남은 재료부터 이어 합니다 (일시정지의 RESUME 과 다릅니다). 못 보내면 false. */
  resumeRun(): boolean {
    return this.sink.publish(this.topic, { data: 'RESUME_RUN' });
  }

  dispose(): void {
    this.clearTimer();
    this.stopListening();
  }

  /** 늦게 온 확인도 받아들입니다. 비상 정지는 기다리던 요청을 모두 지웁니다. */
  private confirm(code: EventCode): void {
    const current = this.status.getSnapshot();
    if (current.kind === 'idle') return;
    const confirmed = current.command !== 'ACK_COLLECTED' && CONFIRMED_BY[current.command].includes(code);
    if (!confirmed && code !== 'ESTOP_BUTTON') return;
    this.clearTimer();
    this.status.set(IDLE);
  }

  private clearTimer(): void {
    this.cancelTimeout?.();
    this.cancelTimeout = null;
  }
}
