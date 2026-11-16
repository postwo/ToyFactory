import { ArmSheet } from './ArmSheet';
import { useLiveSnapshot } from './EngineContext';
import { GestureSheet } from './GestureSheet';
import { InstrumentStrip } from './InstrumentStrip';
import { PadSheet } from './PadSheet';
import { PlanSheet } from './PlanSheet';
import { StateBand } from './StateBand';
import { StateLogSheet } from './StateLogSheet';
import { SystemSheet } from './SystemSheet';
import './LiveView.css';

/** 실시간 관제 탭 */
export function LiveView({ hidden }: { readonly hidden: boolean }) {
  const snapshot = useLiveSnapshot();
  const { panel } = snapshot;
  return (
    <main className="live-view" hidden={hidden}>
      <StateBand snapshot={snapshot} />
      <div className="live-main">
        <PlanSheet position={snapshot.position} />
        <div className="side">
          {panel.kind === 'manual' ? <PadSheet pad={panel.pad} /> : <ArmSheet arm={panel.arm} />}
          <GestureSheet gesture={snapshot.gesture} />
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
