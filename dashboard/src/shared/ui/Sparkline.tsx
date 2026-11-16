import { useMemo } from 'react';
import { SparklineGeometry } from '../canvas/SparklineGeometry';

interface SparklineProps {
  readonly values: readonly number[];
  readonly min: number;
  readonly max: number;
  readonly baseline?: boolean;
}

export function Sparkline({ values, min, max, baseline }: SparklineProps) {
  const geometry = useMemo(() => new SparklineGeometry(min, max), [min, max]);
  const points = values.length >= 2 ? geometry.points(values) : null;
  const end = points?.[points.length - 1];
  const { WIDTH, HEIGHT } = SparklineGeometry;
  return (
    <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" aria-hidden="true">
      {baseline && <line className="base" x1="0" x2={WIDTH} y1={HEIGHT / 2} y2={HEIGHT / 2} />}
      {points && <path className="area" d={geometry.area(points)} />}
      {points && <path className="ln" d={geometry.line(points)} />}
      {end && <circle className="end" r="2.2" cx={WIDTH} cy={end[1].toFixed(1)} />}
    </svg>
  );
}
