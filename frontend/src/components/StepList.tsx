import type { RoutePlan } from "../types";

const directionLabels = {
  straight: "Go",
  left: "Left",
  right: "Right",
  arrive: "Done"
};

interface StepListProps {
  route: RoutePlan;
  large?: boolean;
}

export function StepList({ route, large = false }: StepListProps) {
  return (
    <ol className={`step-list ${large ? "step-list--large" : ""}`}>
      {route.steps.map((step, index) => (
        <li key={step.id} className="step-item">
          <span className={`step-badge direction-${step.direction}`}>{directionLabels[step.direction]}</span>
          <div>
            <p>{step.instruction}</p>
            <span>
              Step {index + 1}. {step.detail}
            </span>
          </div>
        </li>
      ))}
    </ol>
  );
}
