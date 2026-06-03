import { useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Camera, CheckCircle2, ChevronLeft, MapPin, Trash2, Upload } from "lucide-react";
import { Button } from "../components/Button";

type CreationStep = "upload" | "define-nodes" | "add-images" | "complete";
type CaptureDirection = "north" | "east" | "south" | "west";

interface DraftNode {
  id: string;
  x: number;
  y: number;
  images: Partial<Record<CaptureDirection, string>>;
}

interface CreateFloorFlowProps {
  onBack: () => void;
  onComplete: () => void;
}

const steps: Array<{ key: CreationStep; label: string }> = [
  { key: "upload", label: "Upload" },
  { key: "define-nodes", label: "Points" },
  { key: "add-images", label: "Photos" },
  { key: "complete", label: "Done" }
];

const directions: CaptureDirection[] = ["north", "east", "south", "west"];

export function CreateFloorFlow({ onBack, onComplete }: CreateFloorFlowProps) {
  const [step, setStep] = useState<CreationStep>("upload");
  const [floorName, setFloorName] = useState("");
  const [floorImage, setFloorImage] = useState<string | null>(null);
  const [nodes, setNodes] = useState<DraftNode[]>([]);
  const floorInputRef = useRef<HTMLInputElement>(null);

  const stepIndex = steps.findIndex((item) => item.key === step);
  const allImagesCaptured =
    nodes.length > 0 &&
    nodes.every((node) => directions.every((direction) => Boolean(node.images[direction])));

  function handleFloorImage(file: File | undefined) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (event) => setFloorImage(String(event.target?.result ?? ""));
    reader.readAsDataURL(file);
  }

  function addNode(event: React.MouseEvent<HTMLDivElement>) {
    if (step !== "define-nodes") return;
    const rect = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width) * 100;
    const y = ((event.clientY - rect.top) / rect.height) * 100;
    const nextNumber = nodes.length + 1;
    setNodes((current) => [...current, { id: `node_${nextNumber}`, x, y, images: {} }]);
  }

  function removeNode(nodeId: string) {
    setNodes((current) =>
      current
        .filter((node) => node.id !== nodeId)
        .map((node, index) => ({ ...node, id: `node_${index + 1}` }))
    );
  }

  function markCaptured(nodeId: string, direction: CaptureDirection, file: File | undefined) {
    if (!file) return;
    setNodes((current) =>
      current.map((node) =>
        node.id === nodeId
          ? { ...node, images: { ...node.images, [direction]: file.name } }
          : node
      )
    );
  }

  function nodeLabel(nodeId: string) {
    return nodeId.replace("node_", "Point ");
  }

  return (
    <div className="create-flow">
      <header className="flow-header">
        <button type="button" onClick={onBack} aria-label="Back">
          <ChevronLeft size={24} />
        </button>
        <h1>Add a place</h1>
        <span aria-hidden="true" />
      </header>

      <div className="flow-progress">
        {steps.map((item, index) => {
          const active = index <= stepIndex;
          return (
            <div key={item.key} className="flow-progress__item">
              <span className={active ? "is-active" : ""}>{active ? <CheckCircle2 size={17} /> : index + 1}</span>
              {index < steps.length - 1 ? <i className={index < stepIndex ? "is-active" : ""} /> : null}
            </div>
          );
        })}
      </div>

      <AnimatePresence mode="wait">
        {step === "upload" ? (
          <motion.section
            key="upload"
            className="flow-panel"
            initial={{ opacity: 0, x: 18 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -18 }}
          >
            <label className="field">
              <span>Place name</span>
              <input
                value={floorName}
                onChange={(event) => setFloorName(event.target.value)}
                placeholder="Level 3, Main building"
              />
            </label>

            <input
              ref={floorInputRef}
              className="visually-hidden"
              type="file"
              accept="image/*"
              onChange={(event) => handleFloorImage(event.target.files?.[0])}
            />

            {!floorImage ? (
              <button className="floor-upload" type="button" onClick={() => floorInputRef.current?.click()}>
                <Upload size={46} />
                <strong>Upload the map</strong>
                <span>Use a clear top-down image of the place.</span>
              </button>
            ) : (
              <div className="floor-upload-preview">
                <img src={floorImage} alt="Uploaded floor map" />
                <button type="button" onClick={() => setFloorImage(null)} aria-label="Remove floor map">
                  <Trash2 size={20} />
                </button>
              </div>
            )}

            <Button fullWidth disabled={!floorName || !floorImage} onClick={() => setStep("define-nodes")}>
              Continue
            </Button>
          </motion.section>
        ) : null}

        {step === "define-nodes" ? (
          <motion.section
            key="define-nodes"
            className="flow-panel"
            initial={{ opacity: 0, x: 18 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -18 }}
          >
            <div className="info-callout">
              <strong>Tap the map to add guide points.</strong>
              <span>Before setup is finished, deleting a point keeps the numbering tidy.</span>
            </div>

            <div className="draft-map" onClick={addNode}>
              {floorImage ? <img src={floorImage} alt="" /> : null}
              {nodes.map((node) => (
                <div
                  key={node.id}
                  className="draft-node"
                  style={{ left: `${node.x}%`, top: `${node.y}%` }}
                >
                  <MapPin size={22} fill="currentColor" />
                  <span>{nodeLabel(node.id)}</span>
                </div>
              ))}
            </div>

            {nodes.length ? (
              <div className="node-admin-list">
                {nodes.map((node) => (
                  <div key={node.id}>
                    <span>{nodeLabel(node.id)}</span>
                    <button type="button" onClick={() => removeNode(node.id)} aria-label={`Delete ${nodeLabel(node.id)}`}>
                      <Trash2 size={18} />
                    </button>
                  </div>
                ))}
              </div>
            ) : null}

            <div className="button-row">
              <Button fullWidth variant="secondary" onClick={() => setStep("upload")}>
                Back
              </Button>
              <Button fullWidth disabled={!nodes.length} onClick={() => setStep("add-images")}>
                Continue
              </Button>
            </div>
          </motion.section>
        ) : null}

        {step === "add-images" ? (
          <motion.section
            key="add-images"
            className="flow-panel"
            initial={{ opacity: 0, x: 18 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -18 }}
          >
            <div className="info-callout">
              <strong>Capture all four directions.</strong>
              <span>Ogen starts learning the place only after every guide point has north, east, south, and west photos.</span>
            </div>

            <div className="capture-node-list">
              {nodes.map((node) => (
                <section key={node.id} className="capture-node-card">
                  <h2>{nodeLabel(node.id)}</h2>
                  <div className="capture-grid">
                    {directions.map((direction) => (
                      <label key={direction} className={node.images[direction] ? "is-captured" : ""}>
                        <Camera size={18} />
                        <span>{direction}</span>
                        <input
                          type="file"
                          accept="image/*"
                          capture="environment"
                          onChange={(event) => markCaptured(node.id, direction, event.target.files?.[0])}
                        />
                      </label>
                    ))}
                  </div>
                </section>
              ))}
            </div>

            <div className="button-row">
              <Button fullWidth variant="secondary" onClick={() => setStep("define-nodes")}>
                Back
              </Button>
              <Button fullWidth disabled={!allImagesCaptured} onClick={() => setStep("complete")}>
                Finish setup
              </Button>
            </div>
          </motion.section>
        ) : null}

        {step === "complete" ? (
          <motion.section
            key="complete"
            className="flow-complete"
            initial={{ opacity: 0, scale: 0.95 }}
            animate={{ opacity: 1, scale: 1 }}
          >
            <div>
              <CheckCircle2 size={58} />
            </div>
            <h2>Place ready</h2>
            <p>
              {floorName} has {nodes.length} guide points. Next, Ogen will describe the photos and make this place searchable for guidance.
            </p>
            <Button fullWidth onClick={onComplete}>
              Back to places
            </Button>
          </motion.section>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
