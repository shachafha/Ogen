import { useRef, useState } from "react";
import { Button } from "./Button";
import { CameraIcon } from "./Icons";

interface CameraCardProps {
  title: string;
  description: string;
  onAction: () => void;
}

export function CameraCard({ title, description, onAction }: CameraCardProps) {
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const uploadInputRef = useRef<HTMLInputElement>(null);
  const [selectedFileName, setSelectedFileName] = useState<string | null>(null);

  function handleFileSelected(file: File | undefined) {
    if (!file) return;
    setSelectedFileName(file.name);
    onAction();
  }

  return (
    <section className="camera-card" aria-label={title}>
      <div className="camera-card__content">
        <div className="camera-card__icon" aria-hidden="true">
          <CameraIcon />
        </div>
        <h2>{title}</h2>
        <p>{description}</p>
        {selectedFileName ? <p className="selected-file">Selected: {selectedFileName}</p> : null}
        <div className="button-row">
          <Button onClick={() => cameraInputRef.current?.click()} fullWidth>
            Take photo
          </Button>
          <Button variant="secondary" onClick={() => uploadInputRef.current?.click()} fullWidth>
            Choose image
          </Button>
        </div>
        <input
          ref={cameraInputRef}
          className="visually-hidden"
          type="file"
          accept="image/*"
          capture="environment"
          onChange={(event) => handleFileSelected(event.target.files?.[0])}
          aria-label="Capture image with camera"
        />
        <input
          ref={uploadInputRef}
          className="visually-hidden"
          type="file"
          accept="image/*"
          onChange={(event) => handleFileSelected(event.target.files?.[0])}
          aria-label="Upload image"
        />
      </div>
    </section>
  );
}
