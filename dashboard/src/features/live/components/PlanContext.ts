import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import { useStore } from '../../../shared/hooks/useStore';
import type { WorkcellLayout } from '../domain/workcellLayout';
import type { PoseFeed, UnityLinkState } from '../link';

/** 평면도가 필요로 하는 것 */
export interface PlanServices {
  readonly pose: PoseFeed;
  readonly layout: WorkcellLayout;
}

export const [PlanProvider, usePlan] = createServiceContext<PlanServices>('Plan');

export function usePoseState(): UnityLinkState {
  return useStore(usePlan().pose.state);
}
