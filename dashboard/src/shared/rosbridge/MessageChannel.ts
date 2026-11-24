export interface ChannelHandlers {
  onOpen(): void;
  onMessage(text: string): void;
  onClose(): void;
}

/** 문자열 메시지를 주고받는 연결 하나. 테스트에서는 가짜로 바꿔 끼웁니다. */
export interface MessageChannel {
  open(handlers: ChannelHandlers): void;
  send(text: string): void;
  close(): void;
}

export type ChannelFactory = () => MessageChannel;
