import { useLiveSnapshot } from './EngineContext';
import { InstrumentStrip } from './InstrumentStrip';
import { useRobotCameras } from './RobotCameraContext';
import { RobotCameraSheet } from './RobotCameraSheet';
import { StateBand } from './StateBand';
import { StateLogSheet } from './StateLogSheet';
import { SystemSheet } from './SystemSheet';
import { UnitySheet } from './UnitySheet';
import './LiveView.css';

/** 실시간 관제 탭 */
export function LiveView({ hidden }: { readonly hidden: boolean }) {
  const snapshot = useLiveSnapshot();
  const cameras = useRobotCameras();
  return (
    <main className="live-view" hidden={hidden}>
      <StateBand snapshot={snapshot} />
      <div className="live-main">
        <UnitySheet />
        <div className="side">
          {cameras.map((camera) => (
            <RobotCameraSheet key={camera.id} camera={camera} />
          ))}
        </div>
      </div>
      <InstrumentStrip readings={snapshot.instruments} />
      <div className="live-lower">
        <StateLogSheet events={snapshot.events} />
        <SystemSheet topics={snapshot.topics} priority={snapshot.priority} tone={snapshot.status.tone} detections={snapshot.detections} />
      </div>
    </main>
  );
}
