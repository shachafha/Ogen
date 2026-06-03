import type { FloorMapData } from "../types";
import { nodeDisplayLabel } from "../lib/format";

interface NodePickerProps {
  floor: FloorMapData;
  label: string;
  value: string;
  onChange: (nodeId: string) => void;
}

export function NodePicker({ floor, label, value, onChange }: NodePickerProps) {
  return (
    <label className="field">
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {floor.nodes.map((node) => (
          <option key={node.id} value={node.id}>
            {node.landmarkHint ? `${nodeDisplayLabel(node)} · ${node.landmarkHint}` : nodeDisplayLabel(node)}
          </option>
        ))}
      </select>
    </label>
  );
}
