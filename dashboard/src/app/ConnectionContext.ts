import { createServiceContext } from '../shared/hooks/createServiceContext';
import type { ConnectionMonitor } from './ConnectionMonitor';

export const [ConnectionMonitorProvider, useConnectionMonitor] = createServiceContext<ConnectionMonitor>('ConnectionMonitor');
