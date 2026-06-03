import { useNavigate } from "react-router";
import { MapPinOff } from "lucide-react";
import { motion } from "motion/react";

export function NotFound() {
  const navigate = useNavigate();

  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-4">
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        className="text-center max-w-md"
      >
        <div className="w-24 h-24 bg-accent rounded-full flex items-center justify-center mx-auto mb-6">
          <MapPinOff className="w-12 h-12 text-primary" />
        </div>
        <h1 className="text-4xl font-bold mb-3">Lost?</h1>
        <p className="text-lg text-muted-foreground mb-8">
          This page doesn't exist. Let's get you back on track.
        </p>
        <button
          onClick={() => navigate("/")}
          className="bg-primary text-primary-foreground px-8 py-4 rounded-2xl font-semibold shadow-lg hover:shadow-xl transition-all"
        >
          Go Home
        </button>
      </motion.div>
    </div>
  );
}
