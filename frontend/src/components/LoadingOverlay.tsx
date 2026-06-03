interface LoadingOverlayProps {
  active: boolean;
  label: string;
}

export function LoadingOverlay({ active, label }: LoadingOverlayProps) {
  if (!active) return null;

  return (
    <div className="loading-overlay" role="status" aria-live="polite">
      <div className="loader" aria-hidden="true" />
      <p>{label}</p>
    </div>
  );
}
