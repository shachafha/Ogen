import type { FloorMapData } from "../types";
import { FloorMap } from "./FloorMap";
import { Building2, ShieldCheck } from "lucide-react";
import { motion } from "motion/react";

interface FloorCardProps {
  floor: FloorMapData;
  selected: boolean;
  onSelect: () => void;
}

export function FloorCard({ floor, selected, onSelect }: FloorCardProps) {
  return (
    <motion.button
      type="button"
      whileTap={{ scale: 0.97 }}
      className={`floor-card tone-${floor.previewTone} ${selected ? "is-selected" : ""}`}
      onClick={onSelect}
      aria-pressed={selected}
    >
      <div className="floor-card__preview">
        <Building2 className="floor-card__watermark" aria-hidden="true" />
        <FloorMap floor={floor} compact />
      </div>
      <div className="floor-card__body">
        <div>
          <p className="eyebrow">{floor.building}</p>
          <h3>{floor.name}</h3>
        </div>
        <p>
          <ShieldCheck size={16} aria-hidden="true" />
          Ready for guidance
        </p>
        <span>{floor.updatedAt}</span>
      </div>
    </motion.button>
  );
}
