import { useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Building2, Camera, MapPin, Navigation, X } from "lucide-react";

interface QuickStartGuideProps {
  open: boolean;
  onClose: () => void;
}

const guideSteps = [
  {
    icon: Building2,
    title: "Choose a place",
    description: "Pick where you are, or add a new place with guided setup.",
    tone: "guide-tone-a"
  },
  {
    icon: Camera,
    title: "Find your location",
    description: "Take a photo. Ogen uses nearby details to find where to start.",
    tone: "guide-tone-b"
  },
  {
    icon: Navigation,
    title: "Navigate safely",
    description: "Get clear step-by-step guidance with large, readable instructions.",
    tone: "guide-tone-c"
  },
  {
    icon: MapPin,
    title: "Trust guide points",
    description: "Nearby room names can help, but Ogen uses fixed guide points for reliable routing.",
    tone: "guide-tone-d"
  }
];

export function QuickStartGuide({ open, onClose }: QuickStartGuideProps) {
  const [step, setStep] = useState(0);
  const activeStep = guideSteps[step];
  const Icon = activeStep.icon;

  function next() {
    if (step < guideSteps.length - 1) {
      setStep((value) => value + 1);
      return;
    }
    onClose();
  }

  return (
    <AnimatePresence>
      {open ? (
        <motion.div
          className="guide-layer"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
        >
          <motion.section
            className="guide-card"
            initial={{ opacity: 0, scale: 0.95, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 12 }}
            role="dialog"
            aria-modal="true"
            aria-labelledby="guide-title"
          >
            <button className="guide-close" type="button" onClick={onClose} aria-label="Close guide">
              <X size={20} />
            </button>

            <AnimatePresence mode="wait">
              <motion.div
                key={activeStep.title}
                initial={{ opacity: 0, x: 18 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -18 }}
                className="guide-step"
              >
                <div className={`guide-icon ${activeStep.tone}`}>
                  <Icon size={44} />
                </div>
                <h2 id="guide-title">{activeStep.title}</h2>
                <p>{activeStep.description}</p>
              </motion.div>
            </AnimatePresence>

            <div className="guide-dots" aria-label="Guide progress">
              {guideSteps.map((item, index) => (
                <button
                  key={item.title}
                  type="button"
                  className={index === step ? "is-active" : ""}
                  onClick={() => setStep(index)}
                  aria-label={`Go to guide step ${index + 1}`}
                />
              ))}
            </div>

            <button className="button button--primary button--full" type="button" onClick={next}>
              {step < guideSteps.length - 1 ? "Next" : "Get started"}
            </button>
            {step < guideSteps.length - 1 ? (
              <button className="guide-skip" type="button" onClick={onClose}>
                Skip guide
              </button>
            ) : null}
          </motion.section>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
