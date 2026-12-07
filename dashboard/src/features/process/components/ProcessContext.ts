import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import type { ProcessServices } from '../service/createProcessServices';

export const [ProcessProvider, useProcessServices] = createServiceContext<ProcessServices>('ProcessServices');
