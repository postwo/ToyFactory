import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', 'VITE_');
  return {
    plugins: [react()],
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
