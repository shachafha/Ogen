import { useEffect, useState } from "react";
import { getFloorRooms, type RoomExtractionData } from "../lib/api";

export function useFloorRooms(floorId: string | null | undefined) {
  const [roomsData, setRoomsData] = useState<RoomExtractionData | null>(null);

  useEffect(() => {
    if (!floorId) {
      setRoomsData(null);
      return;
    }

    let cancelled = false;
    getFloorRooms(floorId)
      .then((data) => {
        if (!cancelled) setRoomsData(data);
      })
      .catch(() => {
        if (!cancelled) setRoomsData(null);
      });

    return () => {
      cancelled = true;
    };
  }, [floorId]);

  return { roomsData, setRoomsData };
}
