import { Building2, ChevronRight } from "lucide-react";
import { motion } from "motion/react";

interface FloorCardProps {
  id: string;
  buildingName: string;
  name: string;
  levelLabel: string;
  imageUrl?: string;
  onClick: () => void;
}

export function FloorCard({ name, buildingName, levelLabel, imageUrl, onClick }: FloorCardProps) {
  return (
    <motion.button
      whileTap={{ scale: 0.97 }}
      onClick={onClick}
      className="w-full bg-white border border-border rounded-2xl overflow-hidden shadow-sm hover:shadow-md transition-all text-left"
    >
      <div className="aspect-[16/9] bg-gradient-to-br from-indigo-100 via-purple-50 to-pink-100 relative overflow-hidden">
        {imageUrl ? (
          <img src={imageUrl} alt={name} className="w-full h-full object-cover" />
        ) : (
          <div className="w-full h-full flex items-center justify-center">
            <Building2 className="w-16 h-16 text-muted-foreground/30" strokeWidth={1.5} />
          </div>
        )}
      </div>
      <div className="p-4">
        <h3 className="text-lg font-semibold mb-1">{name}</h3>
        <div className="flex items-center justify-between text-sm text-muted-foreground">
          <span>{buildingName} · {levelLabel}</span>
          <ChevronRight className="w-4 h-4" />
        </div>
      </div>
    </motion.button>
  );
}
