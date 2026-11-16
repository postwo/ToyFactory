import { cx } from '../../../shared/lib/classNames';
import { Bar, KeyValue, Sheet, toneClass, VoteDots } from '../../../shared/ui';
import { RECOGNITION } from '../domain/manualControl';
import { CAMERA_ZONES } from '../presentation/catalog';
import type { GestureView } from '../presentation/types';
import './GestureSheet.css';

function CameraZones({ gesture }: { readonly gesture: GestureView }) {
  return (
    <div className="cam" aria-label="웹캠 구역">
      {CAMERA_ZONES.map((zone) => (
        <div key={zone.id} className={cx('zone', zone.id === 'cmd' && 'wide', gesture.zone === zone.id && 'on')}>{zone.label}</div>
      ))}
      {gesture.hand && <span className="hand" style={{ left: `${gesture.hand[0]}%`, top: `${gesture.hand[1]}%` }} />}
    </div>
  );
}

export function GestureSheet({ gesture }: { readonly gesture: GestureView }) {
  const { confidence, window, votes } = RECOGNITION;
  return (
    <Sheet title="손동작" meta="/hand_action · PC 3 웹캠">
      <div className={cx('gest', toneClass(gesture.tone))}>
        <CameraZones gesture={gesture} />
        <div>
          <div className="gname"><b>{gesture.name}</b><code className="k">{gesture.code}</code></div>
          <KeyValue className="mt4" label="명령" value={gesture.action} />
          <KeyValue className="mt6" label={`분류 확률 (기준 ${confidence.toFixed(2)})`} value={gesture.confidence.toFixed(2)} />
          <Bar kind="meter" fill={gesture.confidence} marker={confidence} />
          <KeyValue label={`다수결 ${window}프레임 (기준 ${votes})`} value={`${gesture.votes}/${window}`} />
          <VoteDots count={gesture.votes} total={window} />
        </div>
      </div>
    </Sheet>
  );
}
