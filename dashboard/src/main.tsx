import './styles/tokens.css';
import './styles/base.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { AppRoot } from './app/AppRoot';
import { AppServices } from './app/AppServices';

const container = document.getElementById('root');
if (!container) throw new Error('#root 요소가 없습니다.');

/** 페이지 수명 동안 하나만 존재하는 서비스 묶음 */
const services = new AppServices();
window.addEventListener('pagehide', () => services.dispose());

createRoot(container).render(
  <StrictMode>
    <AppRoot services={services} />
  </StrictMode>,
);
