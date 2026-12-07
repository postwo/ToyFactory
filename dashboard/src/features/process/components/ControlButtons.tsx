import type { OperatorCommand } from '../domain/events';
import type { ControlButton } from '../domain/viewModel';
import type { CommandStatus } from '../service/OperatorCommander';
import type { SafetyStatus } from '../service/SafetyController';

// 글자 기호(⏸)는 글꼴에 따라 컬러 이모지로 그려져 직접 그립니다.
const PLAY = <path d="M3 1.5v11l9-5.5z" fill="currentColor" />;
const PAUSE = <><rect x="2.5" y="1.5" width="3" height="11" fill="currentColor" /><rect x="8.5" y="1.5" width="3" height="11" fill="currentColor" /></>;

function Glyph({ children }: { readonly children: JSX.Element }) {
  return <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">{children}</svg>;
}

const BUTTONS = {
  START: { label: '시작', glyph: PLAY, className: 'ctrl' },
  PAUSE: { label: '정지', glyph: PAUSE, className: 'ctrl' },
  RESUME: { label: '재개', glyph: PLAY, className: 'ctrl' },
  RESET: { label: '원인 확인 후 리셋', glyph: null, className: 'ctrl reset' },
} as const;

export interface ControlButtonsProps {
  readonly control: ControlButton;
  readonly command: CommandStatus;
  readonly safety: SafetyStatus;
  readonly onCommand: (command: OperatorCommand) => void;
  readonly onReset: () => void;
  readonly onEstop: () => void;
  /** 누를 수 없을 때 버튼에 대신 적을 글(예: 동작 중). 있으면 버튼을 잠급니다. */
  readonly lockedLabel?: string | null;
}

interface SlotView {
  readonly className: string;
  readonly label: string;
  readonly glyph: JSX.Element | null;
  readonly waiting: boolean;
}

function slotView(control: Exclude<ControlButton, null>, command: CommandStatus, safety: SafetyStatus): SlotView {
  const button = BUTTONS[control];
  if (control === 'RESET') {
    if (safety.kind === 'resetting') return { className: 'ctrl pending', label: '요청 중…', glyph: null, waiting: true };
    if (safety.kind === 'resetFailed') return { className: 'ctrl timeout', label: '↻ 다시 리셋', glyph: null, waiting: false };
    return { className: button.className, label: button.label, glyph: button.glyph, waiting: false };
  }
  const mine = command.kind !== 'idle' && command.command === control;
  if (mine && command.kind === 'waiting') return { className: 'ctrl pending', label: '요청 중…', glyph: null, waiting: true };
  if (mine && command.kind === 'timeout') return { className: 'ctrl timeout', label: '↻ 다시 시도', glyph: null, waiting: false };
  if (mine && command.kind === 'unsent') return { className: 'ctrl timeout', label: '↻ 다시 시도', glyph: null, waiting: false };
  return { className: button.className, label: button.label, glyph: button.glyph, waiting: false };
}

/** 상태에 따라 바뀌는 제어 버튼과 항상 보이는 비상 정지. 명령은 로봇이 확인한 뒤에만 화면 상태를 바꿉니다. */
export function ControlButtons({ control, command, safety, onCommand, onReset, onEstop, lockedLabel = null }: ControlButtonsProps) {
  const base = control === null ? null : slotView(control, command, safety);
  const locked = base !== null && lockedLabel !== null && !base.waiting;
  const view = locked ? { ...base, className: 'ctrl locked', label: lockedLabel, glyph: null } : base;
  return (
    <div className="actions">
      <div className="ctrl-slot">
        {control !== null && view && (
          <button
              type="button" className={view.className} disabled={view.waiting || locked} aria-busy={view.waiting || undefined}
              onClick={() => (control === 'RESET' ? onReset() : onCommand(control))}
            >
              {view.waiting && <span className="spin" aria-hidden="true" />}
              {view.glyph && <Glyph>{view.glyph}</Glyph>}
              {view.label}
            </button>
        )}
      </div>
      {/* 비상 정지는 어떤 상태에서도 끄지 않고, 확인 창 없이 바로 보냅니다. */}
      <button type="button" className="estop" aria-label="비상 정지 — 즉시 정지" onClick={onEstop}>
        <span className="sq" aria-hidden="true" />비상 정지
      </button>
    </div>
  );
}
