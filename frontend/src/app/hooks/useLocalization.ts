import { useState } from "react";

export interface LocationResult {
  node: string;
  direction: string;
  confidence: number;
}

export function useLocalization() {
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [result, setResult] = useState<LocationResult | null>(null);

  const analyzeImage = async (image?: File): Promise<LocationResult> => {
    setIsAnalyzing(true);
    
    // Simulate AI processing delay
    await new Promise(resolve => setTimeout(resolve, 2500));

    // Mock result - in production, this would call the vision-language model API
    const mockResults: LocationResult[] = [
      { node: "Reception", direction: "North", confidence: 0.87 },
      { node: "Meeting Room 1", direction: "East", confidence: 0.92 },
      { node: "Kitchen", direction: "South", confidence: 0.78 },
      { node: "Office Area", direction: "West", confidence: 0.85 },
    ];

    const randomResult = mockResults[Math.floor(Math.random() * mockResults.length)];
    
    setResult(randomResult);
    setIsAnalyzing(false);
    
    return randomResult;
  };

  const reset = () => {
    setResult(null);
    setIsAnalyzing(false);
  };

  return {
    analyzeImage,
    isAnalyzing,
    result,
    reset,
  };
}
