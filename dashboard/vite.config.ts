import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { defineConfig, loadEnv, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import { yamlToEnv } from './config/yamlEnv';

const CONFIG_DIR = resolve(__dirname, 'config');

/** 설정을 다시 읽을 때 지난번에 넣은 값을 지우려고 이름을 남깁니다. */
const injected: Set<string> = ((globalThis as { yamlEnvKeys?: Set<string> }).yamlEnvKeys ??= new Set());

const yamlFiles = () => readdirSync(CONFIG_DIR).filter((name) => name.endsWith('.yaml')).map((name) => resolve(CONFIG_DIR, name));

/** config/*.yaml 을 기본값으로 넣습니다. .env 나 셸에 같은 이름이 있으면 그 값이 우선합니다. */
function applyYamlDefaults(mode: string): void {
  for (const key of injected) delete process.env[key];
  injected.clear();
  const own = loadEnv(mode, __dirname, 'VITE_');
  const defaults = yamlToEnv(Object.fromEntries(yamlFiles().map((file) => [file, readFileSync(file, 'utf8')])));
  for (const [key, value] of Object.entries(defaults)) {
    if (key in own) continue;
    process.env[key] = value;
    injected.add(key);
  }
}

/** 개발 서버가 켜진 동안 YAML 을 고치면 .env 처럼 서버를 다시 시작합니다. */
const restartOnYamlChange = (): Plugin => ({
  name: 'restart-on-yaml-change',
  configureServer(server) {
    server.watcher.add(CONFIG_DIR);
    const restart = (file: string) => {
      if (file.startsWith(CONFIG_DIR) && file.endsWith('.yaml')) void server.restart();
    };
    server.watcher.on('add', restart).on('change', restart).on('unlink', restart);
  },
});

export default defineConfig(({ mode }) => {
  applyYamlDefaults(mode);
  const env = loadEnv(mode, __dirname, 'VITE_');
  return {
    plugins: [react(), restartOnYamlChange()],
    server: {
      // 카드 정의와 과일 이름을 로봇 폴더에서 바로 읽습니다 (features/process/service/cardCatalog.ts, features/voice/domain/labels.ts).
      fs: { allow: ['.', '../ros/vision/cards', '../ros/src/glr_bringup/config'] },
      proxy: {
        // 메인 서버에는 CORS 설정이 없어 같은 주소에서 부르는 것처럼 넘깁니다. preview 도 이 설정을 씁니다.
        '/main-server': {
          target: env.VITE_MAIN_SERVER_PROXY_TARGET || 'http://127.0.0.1:8000',
          changeOrigin: true,
          rewrite: (path: string) => path.replace(/^\/main-server/, ''),
        },
      },
    },
  };
});
