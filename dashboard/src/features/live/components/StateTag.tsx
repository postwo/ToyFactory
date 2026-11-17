import { StatusBadge } from '../../../shared/ui';
import { STATES, type StateCode } from '../domain/vocabulary';

/** 상태 코드를 그 상태 색과 아이콘으로 보여 줍니다. */
export function StateTag({ state, dim }: { readonly state: StateCode; readonly dim?: boolean }) {
  return <StatusBadge tone={STATES[state].tone} dim={dim}>{state}</StatusBadge>;
}
