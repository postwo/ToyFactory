import { Sheet } from '../../../shared/ui';
import { VOICE } from '../domain/vocabulary';
import type { StateEvent } from '../simulation/EventLog';
import { StateTag } from './StateTag';
import './StateLogSheet.css';

function EventRow({ event, fresh }: { readonly event: StateEvent; readonly fresh: boolean }) {
  return (
    <tr className={fresh ? 'newrow' : undefined}>
      <td className="mono muted">{event.clock}</td>
      <td><StateTag state={event.from} dim /> <span className="muted">→</span> <StateTag state={event.to} /></td>
      <td className="cause">{event.cause}</td>
      <td className="say">
        {event.voice ? `“${VOICE[event.voice]}”` : event.note && <span className="muted">{event.note}</span>}
      </td>
    </tr>
  );
}

function BootRow() {
  return (
    <tr>
      <td className="mono muted">00:00.0</td>
      <td><StateTag state="IDLE" /></td>
      <td className="cause">BOOT</td>
      <td />
    </tr>
  );
}

export function StateLogSheet({ events }: { readonly events: readonly StateEvent[] }) {
  return (
    <Sheet title="상태 전이" meta="/state_event" aside={<span className="k">최신 순</span>}>
      <div className="logbox scroll">
        <table>
          <thead><tr><th>시각</th><th>전이</th><th>원인</th><th>음성 안내</th></tr></thead>
          <tbody>
            {events.length ? events.map((e, i) => <EventRow key={e.id} event={e} fresh={i === 0} />) : <BootRow />}
          </tbody>
        </table>
      </div>
    </Sheet>
  );
}
