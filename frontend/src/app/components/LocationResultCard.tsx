import { MapPin, Navigation, TrendingUp } from "lucide-react";
import { motion } from "motion/react";

interface LocationResultCardProps {
  nodeName: string;
  direction: string;
  confidence: number;
}

export function LocationResultCard({ nodeName, direction, confidence }: LocationResultCardProps) {
  const confidenceColor = confidence >= 0.8 ? "text-green-600" : confidence >= 0.6 ? "text-yellow-600" : "text-orange-600";
  const confidenceBg = confidence >= 0.8 ? "bg-green-50" : confidence >= 0.6 ? "bg-yellow-50" : "bg-orange-50";

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="bg-white border border-border rounded-2xl p-6 shadow-lg"
    >
      <div className="flex items-start justify-between mb-4">
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <MapPin className="w-5 h-5 text-primary" />
            <span className="text-sm text-muted-foreground">Your Location</span>
          </div>
          <h3 className="text-2xl font-semibold mb-2">{nodeName}</h3>
        </div>
        <div className={`px-3 py-1.5 rounded-full ${confidenceBg} ${confidenceColor} flex items-center gap-1.5`}>
          <TrendingUp className="w-4 h-4" />
          <span className="text-sm font-semibold">{Math.round(confidence * 100)}%</span>
        </div>
      </div>

      <div className="flex items-center gap-2 p-4 bg-accent rounded-xl">
        <Navigation className="w-5 h-5 text-primary" />
        <div>
          <p className="text-sm text-muted-foreground">Facing</p>
          <p className="font-semibold">{direction}</p>
        </div>
      </div>
    </motion.div>
  );
}
