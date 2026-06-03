import type { ExtractedRoom } from "../lib/api";

export function RoomLayer({
  imageWidth,
  imageHeight,
  rooms,
  selectedRoomId = null,
  onSelectRoom,
  readOnly = false,
}: {
  imageWidth: number;
  imageHeight: number;
  rooms: ExtractedRoom[];
  selectedRoomId?: string | null;
  onSelectRoom?: (roomId: string) => void;
  readOnly?: boolean;
}) {
  if (!imageWidth || !imageHeight || rooms.length === 0) return null;

  return (
    <svg
      className={`absolute inset-0 h-full w-full ${readOnly ? "pointer-events-none" : "pointer-events-auto"}`}
      viewBox={`0 0 ${imageWidth} ${imageHeight}`}
      preserveAspectRatio="xMidYMin meet"
      aria-label="Detected rooms"
    >
      <defs>
        <filter id="shared-room-shadow" x="-10%" y="-10%" width="120%" height="120%">
          <feDropShadow dx="0" dy="3" stdDeviation="3" floodColor="#0f172a" floodOpacity="0.22" />
        </filter>
      </defs>
      {rooms.map((room) => {
        const selected = room.id === selectedRoomId;
        const points = room.polygon.map((point) => `${point.x},${point.y}`).join(" ");
        const labelPoint = room.polygon[0] ?? { x: 0, y: 0 };

        return (
          <g key={room.id}>
            <polygon
              points={points}
              role={readOnly ? undefined : "button"}
              tabIndex={readOnly ? undefined : 0}
              aria-label={`${room.label} ${room.type}`}
              onClick={(event) => {
                if (readOnly || !onSelectRoom) return;
                event.stopPropagation();
                onSelectRoom(room.id);
              }}
              onKeyDown={(event) => {
                if (readOnly || !onSelectRoom) return;
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onSelectRoom(room.id);
                }
              }}
              fill={selected ? "rgba(37, 99, 235, 0.30)" : "rgba(37, 99, 235, 0.12)"}
              stroke={selected ? "#1d4ed8" : "#2563eb"}
              strokeWidth={selected ? 3 : 1.6}
              filter={selected ? "url(#shared-room-shadow)" : undefined}
              style={{ cursor: readOnly ? "default" : "pointer" }}
            />
            {selected ? (
              <text
                x={labelPoint.x}
                y={labelPoint.y}
                dx="8"
                dy="18"
                fill="#0f172a"
                fontSize="18"
                fontWeight="700"
                paintOrder="stroke"
                stroke="white"
                strokeWidth="4"
              >
                {room.label}
              </text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}
