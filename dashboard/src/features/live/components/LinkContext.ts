import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import { useStore } from '../../../shared/hooks/useStore';
import type { UnityLink, UnityLinkState } from '../link';

export const [UnityLinkProvider, useUnityLink] = createServiceContext<UnityLink>('UnityLink');

export function useUnityLinkState(): UnityLinkState {
  return useStore(useUnityLink().state);
}
