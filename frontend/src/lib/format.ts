import type { FloorNode } from "../types";

export function nodeShortLabel(nodeId: string): string {
  return nodeId.replace("node_", "Point ");
}

export function nodeDisplayLabel(node: FloorNode): string {
  return node.label || nodeShortLabel(node.id);
}

export function nodeAccessibleLabel(node: FloorNode): string {
  const base = nodeDisplayLabel(node);
  return node.landmarkHint ? `${base}, nearby ${node.landmarkHint}` : base;
}
