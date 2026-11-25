import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import type { CameraControl } from '../camera';

export const [CameraControlProvider, useCameraControl] = createServiceContext<CameraControl>('CameraControl');
