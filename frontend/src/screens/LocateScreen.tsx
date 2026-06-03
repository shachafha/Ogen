import { useState } from "react";
import { Button } from "../components/Button";
import { CameraCard } from "../components/CameraCard";
import { FloorMap } from "../components/FloorMap";
import { LocationResultCard } from "../components/LocationResultCard";
import { LoadingOverlay } from "../components/LoadingOverlay";
import type { FloorMapData, LocalizationResult } from "../types";
import { Camera, CheckCircle2 } from "lucide-react";
import { motion } from "motion/react";

interface LocateScreenProps {
  floor: FloorMapData;
  result: LocalizationResult | null;
  onAnalyze: () => void;
  onNavigate: () => void;
}

export function LocateScreen({ floor, result, onAnalyze, onNavigate }: LocateScreenProps) {
  const [loading, setLoading] = useState(false);
  const [state, setState] = useState<"idle" | "analyzing" | "result">(
    result ? "result" : "idle"
  );

  function analyze() {
    setLoading(true);
    setState("analyzing");
    window.setTimeout(() => {
      onAnalyze();
      setLoading(false);
      setState("result");
    }, 900);
  }

  return (
    <div className="screen locate-screen">
      <header className="screen-intro">
        <div className="screen-intro__icon" aria-hidden="true">
          <Camera size={34} />
        </div>
        <p className="eyebrow">Find me</p>
        <h1>Find my location</h1>
        <p>Take a quick photo of what is around you. Ogen will figure out where to start.</p>
      </header>

      {state === "idle" ? (
        <motion.div className="locate-primary" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}>
          <CameraCard
            title="Capture your surroundings"
            description="Hold still and include stable signs, doors, or corridor geometry."
            onAction={analyze}
          />
          <aside className="tip-card">
            <strong>Tip for best results</strong>
            <p>Stand still, avoid blurry motion, and include permanent features rather than people.</p>
          </aside>
        </motion.div>
      ) : null}

      {state === "analyzing" ? (
        <section className="analysis-card" aria-live="polite">
          <div className="analysis-orb">
            <span />
          </div>
          <h2>Analyzing image</h2>
          <p>Looking for your position in this place.</p>
          <div className="analysis-list">
            <span>Processing image</span>
            <span>Comparing nearby details</span>
            <span>Choosing the most likely spot</span>
          </div>
        </section>
      ) : null}

      {state === "result" && result ? (
        <div className="result-stack">
          <div className="success-icon" aria-hidden="true">
            <CheckCircle2 size={42} />
          </div>
          <LocationResultCard result={result} />
          <div className="button-row">
            <Button fullWidth onClick={onNavigate}>
              Navigate from here
            </Button>
            <Button fullWidth variant="secondary" onClick={() => setState("idle")}>
              Try again
            </Button>
          </div>
        </div>
      ) : null}

      <section className="map-result-card">
        <div className="section-title">
          <h2>{result ? "You are here" : "Selected place"}</h2>
          <span>{floor.name}</span>
        </div>
        <FloorMap floor={floor} currentNodeId={result?.nodeId} />
      </section>

      <LoadingOverlay active={loading} label="Analyzing image…" />
    </div>
  );
}
