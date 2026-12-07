// 로봇과 같은 파일을 읽어, 카드 내용을 두 곳에서 따로 고치지 않게 합니다 (vite.config.ts 의 fs.allow).
import cards from '../../../../../ros/vision/cards/card_orders.json';
import type { CardCatalog } from '../domain/cards';

export const CARD_CATALOG: CardCatalog = cards;
