/* 재현할 때 실제 연결·시계·알람·발행 대신 끼우는 부품 */
import type { Clock } from '../../../shared/lib/clock';
import { Store } from '../../../shared/lib/Store';
import type {
  ConnectionState, Timers, TopicHandler, TopicSink, TopicSource, TopicSubscription,
} from '../../../shared/rosbridge';

/** 녹화한 메시지를 구독자에게 흘려보내는 통로. 밖으로는 아무것도 보내지 않습니다. */
export class ReplaySource implements TopicSource, TopicSink {
  readonly state = new Store<ConnectionState>('open');
  private readonly handlers = new Map<TopicHandler, string>();

  subscribe(subscription: TopicSubscription, handler: TopicHandler): () => void {
    this.handlers.set(handler, subscription.topic);
    return () => {
      this.handlers.delete(handler);
    };
  }

  advertise(): void {}

  publish(): boolean {
    return false;
  }

  emit(topic: string, message: unknown): void {
    this.handlers.forEach((subscribed, handler) => {
      if (subscribed === topic) handler(message);
    });
  }
}

export class ReplayClock implements Clock {
  constructor(public time: number) {}

  now(): number {
    return this.time;
  }
}

/** 반복 알람은 재생 위치가 움직일 때 tick() 으로 직접 울립니다. */
export class ReplayTimers implements Timers {
  private readonly tasks = new Set<() => void>();

  after(): () => void {
    return () => undefined;
  }

  every(_ms: number, task: () => void): () => void {
    this.tasks.add(task);
    return () => {
      this.tasks.delete(task);
    };
  }

  tick(): void {
    this.tasks.forEach((task) => task());
  }
}

export interface ReplayControl {
  /** 빈 문자열이면 재현을 끝내고 실시간으로 돌아간다는 뜻 */
  readonly run_id: string;
  /** 실행 시작부터의 초 */
  readonly t: number;
  readonly playing: boolean;
  /** true 면 따라 움직이지 말고 그 자세로 바로 옮깁니다. */
  readonly seeking: boolean;
}

export interface ReplayRoute {
  /** 녹화된 토픽 이름 */
  readonly from: string;
  /** 다시 내보낼 이름. 반드시 /replay/ 로 시작 */
  readonly to: `/replay/${string}`;
  readonly type: string;
  /** 있으면 녹화의 첫 값을 이 이름으로도 보냅니다(LIMO 의 출발점) */
  readonly originTo?: `/replay/${string}`;
}

export const CONTROL_TOPIC = '/replay/control';

/** Unity 에 재현 값을 보냅니다. 원래 토픽 이름으로는 보낼 수 없게 /replay/ 경로만 다룹니다. */
export class ReplayPublisher {
  private readonly latest = new Map<ReplayRoute, unknown>();
  private readonly origins = new Map<ReplayRoute, unknown>();

  constructor(private readonly sink: TopicSink, private readonly routes: readonly ReplayRoute[]) {
    routes.forEach((route) => {
      sink.advertise(route.to, route.type);
      if (route.originTo) sink.advertise(route.originTo, route.type);
    });
    sink.advertise(CONTROL_TOPIC, 'std_msgs/String');
  }

  /** 재현할 녹화를 바꿉니다. 첫 값이 필요한 토픽은 바로 보냅니다. */
  load(messages: readonly { readonly topic: string; readonly msg: unknown }[]): void {
    this.latest.clear();
    this.origins.clear();
    this.routes.filter((route) => route.originTo).forEach((route) => {
      const first = messages.find((message) => message.topic === route.from);
      if (first) this.origins.set(route, first.msg);
    });
    this.sendOrigins();
  }

  /** 시점을 뒤로 옮기면 지난 위치의 마지막 값은 버립니다. */
  rewind(): void {
    this.latest.clear();
  }

  /** Unity 입력이 아닌 토픽은 버립니다. */
  forward(topic: string, message: unknown): void {
    const route = this.routes.find((candidate) => candidate.from === topic);
    if (!route) return;
    this.latest.set(route, message);
    this.sink.publish(route.to, message);
  }

  /** 늦게 붙었거나 놓친 Unity 를 위해 출발점과 마지막 값을 다시 보냅니다. */
  resend(): void {
    this.sendOrigins();
    this.latest.forEach((message, route) => this.sink.publish(route.to, message));
  }

  control(control: ReplayControl): void {
    this.sink.publish(CONTROL_TOPIC, { data: JSON.stringify(control) });
  }

  private sendOrigins(): void {
    this.origins.forEach((message, route) => this.sink.publish(route.originTo!, message));
  }
}
