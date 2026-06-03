import { ArrowLeft, ArrowRight, ArrowUp, MapPin } from "lucide-react";
import { motion } from "motion/react";
import type { RouteStep } from "../types";

interface NavigationStepCardProps {
  step: RouteStep;
  currentStep: number;
  totalSteps: number;
}

export function NavigationStepCard({ step, currentStep, totalSteps }: NavigationStepCardProps) {
  const DirectionIcon = step.direction === "left" ? ArrowLeft : step.direction === "right" ? ArrowRight : ArrowUp;
  const progress = Math.round((currentStep / totalSteps) * 100);

  return (
    <motion.section
      className="navigation-step-card"
      initial={{ opacity: 0, scale: 0.96 }}
      animate={{ opacity: 1, scale: 1 }}
      aria-live="polite"
    >
      <div className="step-progress">
        <span>
          Step {currentStep} of {totalSteps}
        </span>
        <div className="step-progress__track" aria-hidden="true">
          <div style={{ width: `${progress}%` }} />
        </div>
      </div>

      <div className="direction-orb">
        <DirectionIcon size={68} strokeWidth={2.5} />
      </div>

      <h2>{step.instruction}</h2>
      <div className="step-next">
        <MapPin size={19} />
        <span>{step.detail}</span>
      </div>
    </motion.section>
  );
}
