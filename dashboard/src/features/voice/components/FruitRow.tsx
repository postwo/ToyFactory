import { FruitIcon, type FruitId } from '../../process';
import { FRUIT_NAMES } from '../domain/labels';

interface FruitRowProps {
  readonly fruits: readonly FruitId[];
  /** 칸마다 붙일 표시: done(끝남) · now(지금) · changed(바뀜) */
  readonly mark?: (index: number) => 'done' | 'now' | 'changed' | undefined;
  readonly label?: string;
}

/** 번호가 붙은 과일 한 줄 */
export function FruitRow({ fruits, mark, label }: FruitRowProps) {
  return (
    <div className="ai-items">
      {label && <span className="muted ai-line-label">{label}</span>}
      {fruits.map((fruit, i) => (
        <span key={`${i}-${fruit}`} className={`ai-item ${mark?.(i) ?? ''}`.trim()}>
          <small>{i + 1}</small>
          <FruitIcon fruit={fruit} />
          {FRUIT_NAMES[fruit]}
        </span>
      ))}
    </div>
  );
}
