// 로봇·AI 서버와 같은 파일을 읽어 과일 이름을 한곳에서 고칩니다 (vite.config.ts 의 fs.allow).
import names from '../../../../../ros/src/glr_bringup/config/fruit_names.json';
import type { FruitId } from './events';

export const FRUIT_NAMES: Readonly<Record<FruitId, string>> = names;

export const fruitName = (fruit: FruitId): string => FRUIT_NAMES[fruit] ?? fruit;
