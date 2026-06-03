import { Volume2 } from "lucide-react";

interface SettingsScreenProps {
  isAdmin: boolean;
  onAdminChange: (value: boolean) => void;
}

export function SettingsScreen({ isAdmin, onAdminChange }: SettingsScreenProps) {
  return (
    <div className="screen settings-screen">
      <header className="screen-intro">
        <div className="screen-intro__icon" aria-hidden="true">
          <Volume2 size={34} />
        </div>
        <p className="eyebrow">Preferences</p>
        <h1>Navigation preferences</h1>
        <p>Keep guidance readable, high contrast, and ready for voice-first use.</p>
      </header>

      <section className="settings-list">
        <label className="toggle-row">
          <span>
            <strong>Admin mode</strong>
            <small>Create places and edit guide points.</small>
          </span>
          <input
            type="checkbox"
            checked={isAdmin}
            onChange={(event) => onAdminChange(event.target.checked)}
          />
        </label>
        <label className="toggle-row">
          <span>
            <strong>Voice guidance</strong>
            <small>Speak each live navigation step.</small>
          </span>
          <input type="checkbox" defaultChecked />
        </label>
        <label className="toggle-row">
          <span>
            <strong>High contrast map</strong>
            <small>Increase point and route contrast.</small>
          </span>
          <input type="checkbox" defaultChecked />
        </label>
        <label className="toggle-row">
          <span>
            <strong>Large instructions</strong>
            <small>Use larger text in live mode.</small>
          </span>
          <input type="checkbox" defaultChecked />
        </label>
      </section>

      <section className="action-card">
        <strong>Backend</strong>
        <p>Connected to local FastAPI service when configured.</p>
      </section>
    </div>
  );
}
