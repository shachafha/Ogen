import { ArrowRight, ArrowLeft, ArrowUp, MapPin } from "lucide-react";
import { motion } from "motion/react";

interface NavigationStepCardProps {
  instruction: string;
  currentStep: number;
  totalSteps: number;
  nextNode?: string;
  direction?: "left" | "right" | "straight";
}

export function NavigationStepCard({ 
  instruction, 
  currentStep, 
  totalSteps, 
  nextNode,
  direction = "straight" 
}: NavigationStepCardProps) {
  const DirectionIcon = direction === "left" ? ArrowLeft : direction === "right" ? ArrowRight : ArrowUp;

  return (
    <motion.div
      initial={{ opacity: 0, scale: 0.95 }}
      animate={{ opacity: 1, scale: 1 }}
      className="bg-white rounded-3xl p-8 shadow-2xl border border-border"
    >
      <div className="flex items-center justify-between mb-6">
        <span className="text-sm text-muted-foreground font-medium">
          Step {currentStep} of {totalSteps}
        </span>
        <div className="h-2 flex-1 bg-accent rounded-full mx-4 overflow-hidden">
          <div 
            className="h-full bg-gradient-to-r from-indigo-500 to-purple-500 rounded-full transition-all duration-500"
            style={{ width: `${(currentStep / totalSteps) * 100}%` }}
          />
        </div>
      </div>

      <div className="flex items-center justify-center mb-8">
        <div className="w-32 h-32 bg-gradient-to-br from-indigo-100 to-purple-100 rounded-full flex items-center justify-center">
          <DirectionIcon className="w-16 h-16 text-primary" strokeWidth={2.5} />
        </div>
      </div>

      <h2 className="text-3xl font-bold text-center mb-4 leading-tight">
        {instruction}
      </h2>

      {nextNode && (
        <div className="flex items-center justify-center gap-2 text-muted-foreground mt-6 p-4 bg-accent rounded-xl">
          <MapPin className="w-5 h-5" />
          <span className="text-sm">Next: <span className="font-semibold text-foreground">{nextNode}</span></span>
        </div>
      )}
    </motion.div>
  );
}
