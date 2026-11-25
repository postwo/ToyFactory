/** 화면에 바로 넣을 수 있는 한 장의 영상. src 는 <img> 에 그대로 쓰는 data URL */
export interface VideoFrame {
  readonly src: string;
}

/** 토픽 메시지(JSON)를 VideoFrame 으로 바꿉니다. 형식이 맞지 않으면 null. 메시지 타입이 바뀌면 이 구현만 바꿉니다. */
export interface FrameParser {
  parse(message: unknown): VideoFrame | null;
}
