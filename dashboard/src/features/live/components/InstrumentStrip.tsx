import { cx } from '../../../shared/lib/classNames';
import { Sparkline } from '../../../shared/ui';
import type { InstrumentReading } from '../presentation/Instrument';
import './InstrumentStrip.css';

function InstrumentCell({ reading }: { readonly reading: InstrumentReading }) {
  const { spec } = reading;
  return (
    <div className={cx('cell', reading.warn && 'warn')}>
      <span className="k">{spec.label}</span>
      <span className="val">{reading.text}<small>{spec.unit}</small></span>
      <span className="crit">{spec.criterion}</span>
      <Sparkline values={reading.history} min={spec.min} max={spec.max} baseline={spec.baseline} />
    </div>
  );
}

export function InstrumentStrip({ readings }: { readonly readings: readonly InstrumentReading[] }) {
  return (
    <section className="inst" aria-label="주행 지표">
      {readings.map((reading) => <InstrumentCell key={reading.spec.id} reading={reading} />)}
    </section>
  );
}
