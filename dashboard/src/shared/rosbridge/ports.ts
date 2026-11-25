import type { ReadableStore } from '../lib/Store';
import type { ConnectionState, TopicHandler, TopicSubscription } from './RosbridgeClient';

/*
 * 기능 코드가 rosbridge 에 기대하는 것만 담은 경계입니다.
 * 받는 쪽과 보내는 쪽을 나눠, 구독만 하는 코드가 발행 기능을 알지 않게 합니다.
 */

export interface TopicSource {
  readonly state: ReadableStore<ConnectionState>;
  /** 돌려주는 함수를 부르면 구독을 취소합니다. */
  subscribe(subscription: TopicSubscription, handler: TopicHandler): () => void;
}

export interface TopicSink {
  advertise(topic: string, type: string): void;
  /** 보내지 못하면 false */
  publish(topic: string, message: unknown): boolean;
}
