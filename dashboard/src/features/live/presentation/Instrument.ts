import { signed } from '../../../shared/lib/math';
import type { HistoryStore } from '../../../shared/lib/RingBuffer';

export type InstrumentValues = Readonly<Record<string, number | null>>;

export interface InstrumentSpec {
  readonly id: string;
  readonly label: string;
  readonly unit: string;
  readonly criterion: string;
  readonly min: number;
  readonly max: number;
  readonly baseline?: boolean;
  readonly warnBelow?: number;
  readonly warnAbove?: number;
  readonly format: (value: number) => string;
}

export interface InstrumentReading {
  readonly spec: InstrumentSpec;
  readonly text: string;
  readonly warn: boolean;
  readonly history: readonly number[];
}

export const Format = {
  fixed: (digits: number) => (value: number) => value.toFixed(digits),
  signed: (digits: number) => (value: number) => signed(value, digits),
} as const;

/** 계기 묶음: 값을 받아 이력을 쌓고 표시용 읽음값을 만듭니다. 값이 null 이면 '—' 로 보입니다. */
export class InstrumentPanel {
  constructor(private readonly specs: readonly InstrumentSpec[], private readonly histories: HistoryStore) {}

  read(values: InstrumentValues): InstrumentReading[] {
    return this.specs.map((spec) => {
      const value = values[spec.id] ?? null;
      const buffer = this.histories.buffer(spec.id);
      buffer.push(value ?? 0);
      return { spec, text: value == null ? '—' : spec.format(value), warn: this.isWarning(spec, value), history: buffer.toArray() };
    });
  }

  private isWarning(spec: InstrumentSpec, value: number | null): boolean {
    if (value == null) return false;
    return (spec.warnBelow != null && value < spec.warnBelow) || (spec.warnAbove != null && value > spec.warnAbove);
  }
}
