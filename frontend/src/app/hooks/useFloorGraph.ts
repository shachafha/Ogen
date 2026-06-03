import { useEffect, useState } from "react";
import { getFloorGraph, type BackendFloorGraph } from "../lib/api";

export function useFloorGraph(floorId: string | null | undefined) {
  const [graph, setGraph] = useState<BackendFloorGraph | null>(null);

  useEffect(() => {
    if (!floorId) {
      setGraph(null);
      return;
    }

    let cancelled = false;
    getFloorGraph(floorId)
      .then((data) => {
        if (!cancelled) setGraph(data);
      })
      .catch(() => {
        if (!cancelled) setGraph(null);
      });

    return () => {
      cancelled = true;
    };
  }, [floorId]);

  return { graph, setGraph };
}
