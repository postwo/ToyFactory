import type { OperatorCommand } from '../domain/events';
import type { ProcessMode } from '../domain/processState';
import type { Motion } from '../service/MotionTracker';
import type { RobotMotion } from '../service/MotionMonitor';
import type { CommandStatus } from '../service/OperatorCommander';
import type { SafetyStatus } from '../service/SafetyController';

/* 요청 결과와 정지 확인을 작업자가 읽는 문장으로 바꿉니다. */

export interface Notice {
  /** alert 는 지금 사람이 확인해야 하는 것 */
  readonly level: 'alert' | 'info';
  readonly text: string;
}

export const COMMAND_LABELS: Readonly<Record<OperatorCommand, string>> = {
  START: '시작', PAUSE: '정지', RESUME: '재개', ACK_PACK_CHECK: '확인 완료', ACK_MATCH: '조치 완료', ACK_COLLECTED: '회수 완료',
};

const alert = (text: string): Notice => ({ level: 'alert', text });
const info = (text: string): Notice => ({ level: 'info', text });

function safetyNotice(safety: SafetyStatus): Notice[] {
  switch (safety.kind) {
    case 'stopping':
      return [info('비상 정지를 보내는 중입니다')];
    case 'resetting':
      return [info('리셋을 요청하는 중입니다')];
    case 'stopFailed':
      return [alert(`비상 정지를 보내지 못했습니다 · ${safety.reason}. 물리 비상 정지 버튼을 누르세요.`)];
    case 'resetFailed':
      return [alert(`리셋하지 못했습니다 · ${safety.reason}`)];
    case 'unreachable':
      return [alert(`메인 서버에 연결할 수 없습니다 · ${safety.reason}. 화면의 비상 정지가 동작하지 않을 수 있으니 물리 버튼을 준비하세요.`)];
    case 'idle':
      return [];
  }
}

function commandNotice(command: CommandStatus): Notice[] {
  if (command.kind === 'timeout') return [alert(`'${COMMAND_LABELS[command.command]}' 요청에 로봇 응답이 없습니다. 다시 눌러 주세요.`)];
  if (command.kind === 'unsent') return [alert(`로봇과 연결되지 않아 '${COMMAND_LABELS[command.command]}' 요청을 보내지 못했습니다.`)];
  return [];
}

function motionNotice(robot: string, motion: Motion): Notice {
  if (motion === 'still') return info(`${robot} 정지 확인됨`);
  if (motion === 'moving') return alert(`${robot}가 움직이는 중입니다 · 물리 비상 정지 버튼을 누르세요`);
  return alert(`${robot}가 멈췄는지 확인할 수 없습니다 · 눈으로 확인하세요`);
}

export interface NoticeInput {
  readonly mode: ProcessMode;
  readonly safety: SafetyStatus;
  readonly command: CommandStatus;
  readonly motion: RobotMotion;
}

export function noticesFor({ mode, safety, command, motion }: NoticeInput): Notice[] {
  // 정지를 걸었거나 걸려고 실패한 때에만 로봇이 멈췄는지 알립니다.
  const checking = mode === 'ESTOP' || safety.kind === 'stopFailed';
  const robots = checking ? [motionNotice('LIMO', motion.limo), motionNotice('FR5', motion.fr5)] : [];
  return [...safetyNotice(safety), ...robots, ...commandNotice(command)];
}
