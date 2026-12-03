import { useStore } from '../../../shared/hooks/useStore';
import { VIEW_MODES, type ViewModeControl } from '../camera';
import './ViewModeButtons.css';

/** 카메라 칸 머리줄의 1·2·3 버튼. 영상이 들어오지 않으면 누를 수 없습니다. */
export function ViewModeButtons({ control, disabled }: { readonly control: ViewModeControl; readonly disabled: boolean }) {
  const current = useStore(control.current);
  return (
    <div className="view-modes" role="group" aria-label="인식 화면 모드">
      {VIEW_MODES.map(({ key, label }) => (
        <button
          key={key} type="button" title={`${key} ${label}`} disabled={disabled}
          aria-pressed={current === key} onClick={() => control.select(key)}
        >
          {key} {label}
        </button>
      ))}
    </div>
  );
}
