import { ChatSheet } from './ChatSheet';
import { ConnectionBar } from './ConnectionBar';
import { RunPanel } from './RunPanel';
import './LlmView.css';

/** LLM 분석 탭: Ollama 1차 → Claude Code 2차 */
export function LlmView({ hidden }: { readonly hidden: boolean }) {
  return (
    <main hidden={hidden}>
      <ConnectionBar />
      <div className="llmgrid">
        <RunPanel />
        <ChatSheet />
      </div>
    </main>
  );
}
