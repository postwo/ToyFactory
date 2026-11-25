import type { FrameParser, VideoFrame } from './FrameParser';

type Fields = Readonly<Record<string, unknown>>;

const isFields = (value: unknown): value is Fields => typeof value === 'object' && value !== null;

/**
 * sensor_msgs/CompressedImage 를 읽습니다.
 * rosbridge 는 uint8[] 를 base64 문자열로 보내므로 data 를 그대로 data URL 에 붙이면 됩니다.
 * format 에 png 가 들어 있으면 PNG, 그 밖에는 JPEG 로 봅니다 (Unity LimoCameraPublisher 는 "jpeg").
 */
export class CompressedImageParser implements FrameParser {
  parse(message: unknown): VideoFrame | null {
    if (!isFields(message)) return null;
    const { format, data } = message;
    if (typeof data !== 'string' || data.length === 0) return null;
    const mime = typeof format === 'string' && format.toLowerCase().includes('png') ? 'image/png' : 'image/jpeg';
    return { src: `data:${mime};base64,${data}` };
  }
}
