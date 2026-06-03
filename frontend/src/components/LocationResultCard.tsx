import { MapPin, Navigation, TrendingUp } from "lucide-react";
import { motion } from "motion/react";
import type { LocalizationResult } from "../types";

interface LocationResultCardProps {
  result: LocalizationResult;
}

export function LocationResultCard({ result }: LocationResultCardProps) {
  const confidenceClass =
    result.confidence >= 0.8 ? "confidence-good" : result.confidence >= 0.6 ? "confidence-mid" : "confidence-low";

  return (
    <motion.section
      className="location-result-card"
      initial={{ opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      aria-label="Location result"
    >
      <div className="location-result-card__top">
        <div>
          <div className="label-row">
            <MapPin size={19} />
            <span>Your location</span>
          </div>
          <h2>{result.nodeLabel}</h2>
          {result.landmarkHint ? <p>Nearby: {result.landmarkHint}</p> : null}
        </div>
        <div className={`confidence-pill ${confidenceClass}`}>
          <TrendingUp size={16} />
          <span>{Math.round(result.confidence * 100)}%</span>
        </div>
      </div>

      <div className="direction-card">
        <Navigation size={20} />
        <div>
          <span>Facing</span>
          <strong>{result.direction}</strong>
        </div>
      </div>
      <p className="result-explanation">{result.explanation}</p>
    </motion.section>
  );
}
