import type { ChannelHandlers, MessageChannel } from './MessageChannel';

type SocketFactory = (url: string) => WebSocket;

/** 브라우저 WebSocket 으로 만든 MessageChannel */
export class WebSocketChannel implements MessageChannel {
  private socket: WebSocket | null = null;

  constructor(
    private readonly url: string,
    private readonly createSocket: SocketFactory = (target) => new WebSocket(target),
  ) {}

  open(handlers: ChannelHandlers): void {
    const socket = this.createSocket(this.url);
    this.socket = socket;
    socket.onopen = () => handlers.onOpen();
    socket.onmessage = (event) => {
      if (typeof event.data === 'string') handlers.onMessage(event.data);
    };
    // 에러 뒤에는 항상 close 가 이어지므로 재연결 판단은 onClose 한 곳에서만 합니다.
    socket.onclose = () => handlers.onClose();
  }

  send(text: string): void {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(text);
  }

  close(): void {
    const socket = this.socket;
    this.socket = null;
    if (!socket) return;
    socket.onopen = socket.onmessage = socket.onclose = null;
    socket.close();
  }
}
