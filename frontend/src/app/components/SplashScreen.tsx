import { motion } from "motion/react";

const ogenLogo = "/logo.png";

interface SplashScreenProps {
  onComplete?: () => void;
}

export function SplashScreen({ onComplete }: SplashScreenProps) {
  return (
    <motion.div
      initial={{ opacity: 1 }}
      animate={{ opacity: 0 }}
      transition={{ delay: 2, duration: 0.5 }}
      onAnimationComplete={onComplete}
      className="fixed inset-0 bg-gradient-to-br from-primary via-accent to-card z-50 flex items-center justify-center"
    >
      <motion.div
        initial={{ scale: 0.8, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ duration: 0.5 }}
        className="text-center"
      >
        <motion.img
          src={ogenLogo}
          alt="Ogen"
          className="h-20 w-auto mx-auto mb-4 brightness-0 invert"
          animate={{ y: [0, -10, 0] }}
          transition={{ repeat: Infinity, duration: 2, ease: "easeInOut" }}
        />
        <motion.p
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 0.5 }}
          className="text-primary-foreground text-xl font-semibold"
        >
          Guidance that starts where you are
        </motion.p>
      </motion.div>
    </motion.div>
  );
}
