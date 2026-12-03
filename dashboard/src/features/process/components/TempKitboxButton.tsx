import { useStore } from '../../../shared/hooks/useStore';
import { useProcessServices } from './ProcessContext';

const ASK = '로봇 팔이 작업박스 자세(scan_workbox_r)로 움직입니다. 팔 주변이 비어 있나요?';

/** [임시] 팔을 작업박스 보는 자세(scan_workbox_r)로 보내는 머리줄 가운데 버튼. 실행기(kitting_launcher.py)가 받아 실행합니다. */
export function TempKitboxButton() {
  const { store, liveStore, commander } = useProcessServices();
  const { process } = useStore(store.snapshot);
  // 재현 중이거나 공정이 대기·완료가 아니면 누를 수 없습니다.
  const locked = liveStore !== null || (process.mode !== 'IDLE' && process.mode !== 'DONE');
  return (
    <button
      type="button" className="temp-kitbox" disabled={locked} title="임시 버튼 · 로봇 팔이 움직입니다"
      onClick={() => {
        if (window.confirm(ASK) && !commander.moveToKitbox()) window.alert('rosbridge 에 연결되지 않아 보내지 못했습니다.');
      }}
    >
      작업박스 자세로 <small>임시</small>
    </button>
  );
}
