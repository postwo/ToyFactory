import { FailureAnalysisSheet } from './FailureAnalysisSheet';
import { FaultEvalSheet } from './FaultEvalSheet';
import { ScenarioSheet } from './ScenarioSheet';
import './ScenarioView.css';

interface ScenarioViewProps {
  readonly hidden: boolean;
  readonly onOpenLlm: () => void;
}

/** 시나리오 판정 탭 */
export function ScenarioView({ hidden, onOpenLlm }: ScenarioViewProps) {
  return (
    <main hidden={hidden}>
      <div className="testgrid">
        <ScenarioSheet />
        <div className="side">
          <FailureAnalysisSheet onOpenLlm={onOpenLlm} />
          <FaultEvalSheet />
        </div>
      </div>
    </main>
  );
}
