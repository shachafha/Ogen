import { useState } from "react";
import { useParams, useNavigate } from "react-router";
import { ChevronLeft, Volume2, X, CheckCircle2 } from "lucide-react";
import { NavigationStepCard } from "../components/NavigationStepCard";
import { motion, AnimatePresence } from "motion/react";

// Mock navigation steps
const navigationSteps = [
  { instruction: "Turn Right", direction: "right" as const, nextNode: "Meeting Room 1" },
  { instruction: "Go Straight", direction: "straight" as const, nextNode: "Kitchen" },
  { instruction: "Turn Left", direction: "left" as const, nextNode: "Office Area" },
  { instruction: "Go Straight", direction: "straight" as const, nextNode: "Destination" },
];

export function NavigationMode() {
  const { destinationId } = useParams();
  const navigate = useNavigate();
  const [currentStep, setCurrentStep] = useState(1);
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [isComplete, setIsComplete] = useState(false);

  const currentStepData = navigationSteps[currentStep - 1];
  const totalSteps = navigationSteps.length;

  const handleNext = () => {
    if (currentStep < totalSteps) {
      setCurrentStep(currentStep + 1);
    } else {
      setIsComplete(true);
    }
  };

  const handleCancel = () => {
    navigate(-1);
  };

  return (
    <div className="min-h-screen bg-gradient-to-b from-indigo-50 via-purple-50 to-white pb-20">
      <div className="max-w-screen-sm mx-auto h-screen flex flex-col">
        {/* Header */}
        <header className="px-4 py-4 flex items-center justify-between bg-white/80 backdrop-blur-sm sticky top-0 z-10 border-b border-border">
          <button
            onClick={handleCancel}
            className="p-2 -ml-2 rounded-full hover:bg-accent transition-colors"
            aria-label="Cancel"
          >
            <X className="w-6 h-6" />
          </button>
          <h1 className="text-lg font-semibold">Navigation</h1>
          <button
            onClick={() => setVoiceEnabled(!voiceEnabled)}
            className={`p-2 -mr-2 rounded-full transition-colors ${
              voiceEnabled ? "bg-primary text-white" : "hover:bg-accent"
            }`}
            aria-label="Toggle voice"
          >
            <Volume2 className="w-6 h-6" />
          </button>
        </header>

        <AnimatePresence mode="wait">
          {!isComplete ? (
            <motion.div
              key="navigation"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="flex-1 flex flex-col justify-center p-6"
            >
              <NavigationStepCard
                instruction={currentStepData.instruction}
                currentStep={currentStep}
                totalSteps={totalSteps}
                nextNode={currentStepData.nextNode}
                direction={currentStepData.direction}
              />

              <motion.button
                whileTap={{ scale: 0.97 }}
                onClick={handleNext}
                className="w-full bg-primary text-primary-foreground rounded-2xl p-6 mt-8 shadow-lg hover:shadow-xl transition-all"
              >
                <span className="text-xl font-semibold">
                  {currentStep < totalSteps ? "Next Step" : "Complete"}
                </span>
              </motion.button>

              {/* Mini Map Indicator */}
              <div className="mt-6 p-4 bg-white rounded-2xl border border-border">
                <div className="flex items-center justify-between text-sm">
                  <span className="text-muted-foreground">Distance remaining</span>
                  <span className="font-semibold">{(totalSteps - currentStep + 1) * 15}m</span>
                </div>
              </div>
            </motion.div>
          ) : (
            <motion.div
              key="complete"
              initial={{ opacity: 0, scale: 0.9 }}
              animate={{ opacity: 1, scale: 1 }}
              className="flex-1 flex flex-col items-center justify-center p-6 text-center"
            >
              <motion.div
                initial={{ scale: 0 }}
                animate={{ scale: 1 }}
                transition={{ type: "spring", delay: 0.2 }}
                className="w-32 h-32 bg-green-100 rounded-full flex items-center justify-center mb-6"
              >
                <CheckCircle2 className="w-20 h-20 text-green-600" />
              </motion.div>

              <h2 className="text-3xl font-bold mb-3">You've Arrived!</h2>
              <p className="text-lg text-muted-foreground mb-8">
                You have reached your destination
              </p>

              <motion.button
                whileTap={{ scale: 0.97 }}
                onClick={() => navigate("/")}
                className="w-full bg-primary text-primary-foreground rounded-2xl p-6 shadow-lg hover:shadow-xl transition-all"
              >
                <span className="text-xl font-semibold">Return Home</span>
              </motion.button>

              <button
                onClick={() => navigate("/navigate")}
                className="mt-4 text-primary font-semibold"
              >
                Start New Navigation
              </button>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
