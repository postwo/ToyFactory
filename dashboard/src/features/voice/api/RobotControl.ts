/** 화면의 제어 버튼과 같은 길로 명령을 보냅니다. 음성 전용의 다른 길은 두지 않습니다. */
import { CARD_CATALOG, describeProcess, findCard, kitboxView, type ProcessServices } from '../../process';
import type { KitContents } from '../domain/kitbox';
import type { CardLine } from '../domain/types';

export type MotionCommand = 'START' | 'PAUSE' | 'RESUME';

export interface RobotControl {
  /** 비상 정지. 실패하면 이유를, 성공하면 빈 문자열 */
  emergencyStop(): Promise<string>;
  /** 지금 화면에 보이는 제어 버튼. RESET 은 비상 정지 중 */
  button(): MotionCommand | 'RESET' | null;
  /** 보냈으면 true. 연결이 없으면 false */
  send(command: MotionCommand): boolean;
  /** 화면 상태 띠에 보이는 공정 상태 */
  summary(): string;
  /** 시작한 뒤 읽은 카드에서 지금 꼬챙이에 꽂을 순서. 아직 카드를 읽지 않았으면 null */
  cardLine(): CardLine | null;
  /** 화면의 키트박스 칸과 같은 값. 시작 전이면 null */
  kitbox(): KitContents | null;
}

export class ProcessRobotControl implements RobotControl {
  constructor(private readonly process: Pick<ProcessServices, 'safety' | 'commander' | 'store' | 'card'>) {}

  async emergencyStop(): Promise<string> {
    await this.process.safety.stop();
    const status = this.process.safety.status.getSnapshot();
    return status.kind === 'stopFailed' ? status.reason : '';
  }

  button(): MotionCommand | 'RESET' | null {
    return describeProcess(this.process.store.snapshot.getSnapshot().process).control;
  }

  summary(): string {
    return describeProcess(this.process.store.snapshot.getSnapshot().process).banner.title;
  }

  cardLine(): CardLine | null {
    const id = this.process.card.cardId.getSnapshot();
    const card = id === null ? null : findCard(CARD_CATALOG, id);
    if (!card) return null;
    const { round } = this.process.store.snapshot.getSnapshot().process;
    return { card: card.number, round, fruits: card.lines[round - 1]!.fruits };
  }

  kitbox(): KitContents | null {
    const { process } = this.process.store.snapshot.getSnapshot();
    const id = this.process.card.cardId.getSnapshot();
    const view = kitboxView(process, id === null ? null : findCard(CARD_CATALOG, id));
    if (!view) return null;
    const out = (fruit: keyof typeof process.items) => process.items[fruit] === 'skewered';
    const filled = view.cells.flatMap(({ no, fruit }) => (fruit === null ? [] : [{ no, fruit }]));
    return {
      slots: filled.filter(({ fruit }) => !out(fruit)),
      unknownSlot: view.unknownSlot.filter((fruit) => !out(fruit)),
      skewered: filled.map(({ fruit }) => fruit).filter(out),
    };
  }

  send(command: MotionCommand): boolean {
    this.process.commander.send(command);
    return this.process.commander.status.getSnapshot().kind !== 'unsent';
  }
}
