import { useState, useRef } from "react";
import { ChevronLeft, Camera, Upload, CheckCircle2 } from "lucide-react";
import { useNavigate } from "react-router";
import { LocationResultCard } from "../components/LocationResultCard";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { motion } from "motion/react";
import { getSelectedFloorId } from "../lib/floorSelection";

type LocalizationState = "idle" | "analyzing" | "result";

export function LocalizationScreen() {
  const navigate = useNavigate();
  const [state, setState] = useState<LocalizationState>("idle");
  const [result, setResult] = useState<{ node: string; direction: string; confidence: number } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleImageCapture = () => {
    // Simulate AI analysis
    setState("analyzing");
    
    setTimeout(() => {
      // Mock result
      setResult({
        node: "Reception",
        direction: "North",
        confidence: 0.87,
      });
      setState("result");
    }, 2500);
  };

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      handleImageCapture();
    }
  };

  const resetState = () => {
    setState("idle");
    setResult(null);
  };

  return (
    <div className="min-h-screen bg-gradient-to-b from-indigo-50/50 via-white to-white pb-20">
      <div className="max-w-screen-sm mx-auto">
        {/* Header */}
        <header className="px-4 py-4 flex items-center border-b border-border bg-white sticky top-0 z-10">
          <button
            onClick={() => navigate(-1)}
            className="p-2 -ml-2 rounded-full hover:bg-accent transition-colors"
            aria-label="Back"
          >
            <ChevronLeft className="w-6 h-6" />
          </button>
          <h1 className="flex-1 text-xl font-semibold text-center">Find Location</h1>
          <div className="w-10" />
        </header>

        <div className="p-6">
          {/* Idle State */}
          {state === "idle" && (
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              className="space-y-6"
            >
              <div className="text-center mb-8">
                <div className="w-20 h-20 bg-gradient-to-br from-indigo-100 to-purple-100 rounded-full flex items-center justify-center mx-auto mb-4">
                  <Camera className="w-10 h-10 text-primary" />
                </div>
                <h2 className="text-2xl font-bold mb-2">Locate Yourself</h2>
                <p className="text-muted-foreground">
                  Take or upload a photo of your surroundings to identify your location
                </p>
              </div>

              <button
                onClick={handleImageCapture}
                className="w-full bg-primary text-primary-foreground rounded-2xl p-6 flex items-center justify-center gap-3 shadow-lg hover:shadow-xl transition-all"
              >
                <Camera className="w-6 h-6" />
                <span className="text-lg font-semibold">Capture Photo</span>
              </button>

              <div className="relative">
                <div className="absolute inset-0 flex items-center">
                  <div className="w-full border-t border-border" />
                </div>
                <div className="relative flex justify-center">
                  <span className="bg-white px-4 text-sm text-muted-foreground">or</span>
                </div>
              </div>

              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                onChange={handleFileSelect}
                className="hidden"
              />
              
              <button
                onClick={() => fileInputRef.current?.click()}
                className="w-full bg-white border-2 border-primary text-primary rounded-2xl p-6 flex items-center justify-center gap-3 hover:bg-accent transition-all"
              >
                <Upload className="w-6 h-6" />
                <span className="text-lg font-semibold">Upload Photo</span>
              </button>

              <div className="bg-blue-50 border border-blue-200 rounded-xl p-4 mt-6">
                <p className="text-sm text-blue-900">
                  <strong className="font-semibold">Tip:</strong> For best results, capture a clear photo of distinctive features like signs, doors, or furniture.
                </p>
              </div>
            </motion.div>
          )}

          {/* Analyzing State */}
          {state === "analyzing" && (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              className="py-20 text-center"
            >
              <div className="mb-8">
                <div className="w-32 h-32 bg-gradient-to-br from-indigo-100 to-purple-100 rounded-full flex items-center justify-center mx-auto mb-6">
                  <LoadingSpinner size="lg" />
                </div>
                <h2 className="text-2xl font-bold mb-2">Analyzing Image</h2>
                <p className="text-muted-foreground">
                  Using AI to identify your location...
                </p>
              </div>

              <div className="space-y-3 max-w-xs mx-auto">
                {["Processing image", "Matching features", "Calculating position"].map((text, i) => (
                  <motion.div
                    key={text}
                    initial={{ opacity: 0, x: -20 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ delay: i * 0.5 }}
                    className="flex items-center gap-3 text-left"
                  >
                    <div className="w-2 h-2 bg-primary rounded-full" />
                    <span className="text-sm text-muted-foreground">{text}</span>
                  </motion.div>
                ))}
              </div>
            </motion.div>
          )}

          {/* Result State */}
          {state === "result" && result && (
            <motion.div
              initial={{ opacity: 0, scale: 0.95 }}
              animate={{ opacity: 1, scale: 1 }}
              className="space-y-6"
            >
              <div className="text-center mb-6">
                <motion.div
                  initial={{ scale: 0 }}
                  animate={{ scale: 1 }}
                  transition={{ type: "spring", delay: 0.2 }}
                  className="w-20 h-20 bg-green-100 rounded-full flex items-center justify-center mx-auto mb-4"
                >
                  <CheckCircle2 className="w-10 h-10 text-green-600" />
                </motion.div>
                <h2 className="text-2xl font-bold mb-2">Location Found!</h2>
                <p className="text-muted-foreground">
                  We've identified your current position
                </p>
              </div>

              <LocationResultCard
                nodeName={result.node}
                direction={result.direction}
                confidence={result.confidence}
              />

              <div className="space-y-3">
                <button
                  onClick={() => {
                    const floorId = getSelectedFloorId();
                    navigate(floorId ? `/navigate?floorId=${floorId}` : "/navigate");
                  }}
                  className="w-full bg-primary text-primary-foreground rounded-2xl p-5 flex items-center justify-center gap-3 shadow-lg hover:shadow-xl transition-all"
                >
                  <span className="text-lg font-semibold">Navigate from Here</span>
                </button>

                <button
                  onClick={resetState}
                  className="w-full bg-white border-2 border-border text-foreground rounded-2xl p-5 flex items-center justify-center gap-3 hover:bg-accent transition-all"
                >
                  <span className="text-lg font-semibold">Try Again</span>
                </button>
              </div>
            </motion.div>
          )}
        </div>
      </div>
    </div>
  );
}
