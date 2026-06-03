import { useState } from "react";
import { motion, AnimatePresence } from "motion/react";
import { MapPin, Navigation, Camera, Building2, X } from "lucide-react";

interface QuickStartGuideProps {
  isOpen: boolean;
  onClose: () => void;
}

const steps = [
  {
    icon: Building2,
    title: "Choose a Place",
    description: "Pick the building and floor you are visiting.",
    color: "from-primary to-accent",
  },
  {
    icon: Camera,
    title: "Find Yourself",
    description: "Take a photo of your surroundings so Ogen can place you on the map.",
    color: "from-primary to-secondary",
  },
  {
    icon: Navigation,
    title: "Follow the Next Step",
    description: "Choose where you are going and follow one clear instruction at a time.",
    color: "from-secondary to-background",
  },
  {
    icon: MapPin,
    title: "Keep Oriented",
    description: "Use stable visual cues and familiar place names as you move.",
    color: "from-background to-accent",
  },
];

export function QuickStartGuide({ isOpen, onClose }: QuickStartGuideProps) {
  const [currentStep, setCurrentStep] = useState(0);

  const handleNext = () => {
    if (currentStep < steps.length - 1) {
      setCurrentStep(currentStep + 1);
    } else {
      onClose();
    }
  };

  const handleSkip = () => {
    onClose();
  };

  return (
    <AnimatePresence>
      {isOpen && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 bg-primary/60 backdrop-blur-sm z-50 flex items-center justify-center p-4"
        >
          <motion.div
            initial={{ scale: 0.9, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            exit={{ scale: 0.9, opacity: 0 }}
            className="bg-card rounded-3xl max-w-md w-full p-8 relative"
          >
            <button
              onClick={handleSkip}
              className="absolute top-4 right-4 p-2 rounded-full hover:bg-accent transition-colors"
              aria-label="Close"
            >
              <X className="w-5 h-5" />
            </button>

            <AnimatePresence mode="wait">
              <motion.div
                key={currentStep}
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
                className="text-center"
              >
                <div className={`w-24 h-24 bg-gradient-to-br ${steps[currentStep].color} rounded-full flex items-center justify-center mx-auto mb-6`}>
                  {(() => {
                    const Icon = steps[currentStep].icon;
                    return <Icon className="w-12 h-12 text-primary-foreground" />;
                  })()}
                </div>

                <h2 className="text-2xl font-bold mb-3">
                  {steps[currentStep].title}
                </h2>
                <p className="text-muted-foreground text-lg mb-8">
                  {steps[currentStep].description}
                </p>

                {/* Progress Dots */}
                <div className="flex items-center justify-center gap-2 mb-8">
                  {steps.map((_, index) => (
                    <button
                      key={index}
                      onClick={() => setCurrentStep(index)}
                      className={`h-2 rounded-full transition-all ${
                        index === currentStep
                          ? "w-8 bg-primary"
                          : "w-2 bg-muted"
                      }`}
                      aria-label={`Go to step ${index + 1}`}
                    />
                  ))}
                </div>

                <button
                  onClick={handleNext}
                  className="w-full bg-primary text-primary-foreground rounded-2xl p-4 font-semibold shadow-lg hover:shadow-xl transition-all"
                >
                  {currentStep < steps.length - 1 ? "Next" : "Get Started"}
                </button>

                {currentStep < steps.length - 1 && (
                  <button
                    onClick={handleSkip}
                    className="mt-4 text-muted-foreground text-sm"
                  >
                    Skip tutorial
                  </button>
                )}
              </motion.div>
            </AnimatePresence>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
