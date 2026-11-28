import type { OperatorCommand } from '../domain/events';
import type { ControlButton } from '../domain/viewModel';
import type { CommandStatus } from '../service/OperatorCommander';
import type { SafetyStatus } from '../service/SafetyController';

const PLAY = <path d="M3 1.5v11l9-5.5z" fill="currentColor" />;
const PAUSE = <><rect x="2.5" y="1.5" width="3" height="11" fill="currentColor" /><rect x="8.5" y="1.5" width="3" height="11" fill="currentColor" /></>;
const STOP = <rect x="2" y="2" width="10" height="10" fill="currentColor" />;

function Glyph({ children }: { readonly children: JSX.Element }) {
  return <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">{children}</svg>;
}

const BUTTONS = {
  START: { label: '시작', glyph: PLAY, className: 'solid' },
  PAUSE: { label: '정지', glyph: PAUSE, className: 'outline' },
  RESUME: { label: '재개', glyph: PLAY, className: 'solid' },
  RESET: { label: '원인 확인 후 리셋', glyph: null, className: 'outline' },
} as const;

export interface ControlButtonsProps {
  readonly control: ControlButton;
  readonly command: CommandStatus;
  readonly safety: SafetyStatus;
  readonly onCommand: (command: OperatorCommand) => void;
  readonly onReset: () => void;
  readonly onEstop: () => void;
}

/** 상태에 따라 바뀌는 제어 버튼과 항상 보이는 비상 정지 */
export function ControlButtons({ control, command, safety, onCommand, onReset, onEstop }: ControlButtonsProps) {
  const button = control === null ? null : BUTTONS[control];
  const waiting = control === 'RESET'
    ? safety.kind === 'resetting'
    : command.kind === 'waiting' && command.command === control;
  return (
    <div className="p-controls">
      {control !== null && button && (
        <button
          type="button"
          className={`p-btn ${button.className}`}
          disabled={waiting}
          onClick={() => (control === 'RESET' ? onReset() : onCommand(control))}
        >
          {!waiting && button.glyph && <Glyph>{button.glyph}</Glyph>}
          {waiting ? '요청 중…' : button.label}
        </button>
      )}
      {/* 비상 정지는 어떤 상태에서도 끄지 않고, 확인 창 없이 바로 보냅니다. */}
      <button type="button" className="p-btn estop" onClick={onEstop}>
        <Glyph>{STOP}</Glyph>비상 정지
      </button>
    </div>
  );
}
