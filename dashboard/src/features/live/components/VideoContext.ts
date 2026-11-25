import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import { useStore } from '../../../shared/hooks/useStore';
import type { UnityLinkState } from '../link';
import type { VideoFeed, VideoFrame } from '../video';

export const [VideoFeedProvider, useVideoFeed] = createServiceContext<VideoFeed>('VideoFeed');

export function useVideoFrame(): VideoFrame | null {
  return useStore(useVideoFeed().frame);
}

export function useVideoState(): UnityLinkState {
  return useStore(useVideoFeed().state);
}
