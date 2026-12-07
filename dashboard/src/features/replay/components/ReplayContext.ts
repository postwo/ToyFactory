import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import type { Recorder } from '../service/Recorder';
import type { ReplayController } from '../service/ReplayController';

export interface ReplayServices<T = unknown> {
  readonly recorder: Recorder;
  readonly controller: ReplayController<T>;
}

export const [ReplayProvider, useReplayServices] = createServiceContext<ReplayServices>('ReplayServices');
