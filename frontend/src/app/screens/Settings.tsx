import { useEffect, useMemo, useState } from "react";
import {
  ChevronRight,
  Bell,
  Globe,
  Accessibility,
  Info,
  Shield,
  HelpCircle,
  Wrench,
  Check,
} from "lucide-react";
import { motion } from "motion/react";
import { QuickStartGuide } from "../components/QuickStartGuide";
import { BottomSheet } from "../components/BottomSheet";
import { isAdminMode, setAdminMode } from "../lib/admin";
import { HamburgerMenu } from "../components/HamburgerMenu";

const ogenLogo = "/logo.png";

const SETTINGS_STORAGE_KEY = "ogen_user_settings";

type SheetKey = "notifications" | "language" | "accessibility" | "about" | "privacy" | null;
type NotificationPreference = "enabled" | "disabled";
type LanguagePreference = "en" | "es" | "he" | "ar";
type TextSizePreference = "default" | "large" | "largest";

interface UserSettings {
  notifications: NotificationPreference;
  language: LanguagePreference;
  textSize: TextSizePreference;
  highContrast: boolean;
  reducedMotion: boolean;
}

const DEFAULT_SETTINGS: UserSettings = {
  notifications: "disabled",
  language: "en",
  textSize: "default",
  highContrast: false,
  reducedMotion: false,
};

const languageLabels: Record<LanguagePreference, string> = {
  en: "English",
  es: "Spanish",
  he: "Hebrew",
  ar: "Arabic",
};

const textSizeValues: Record<TextSizePreference, string> = {
  default: "16px",
  large: "18px",
  largest: "20px",
};

function readStoredSettings(): UserSettings {
  if (typeof window === "undefined") return DEFAULT_SETTINGS;
  const raw = window.localStorage.getItem(SETTINGS_STORAGE_KEY);
  if (!raw) return DEFAULT_SETTINGS;

  try {
    const parsed = JSON.parse(raw) as Partial<UserSettings>;
    return {
      notifications:
        parsed.notifications === "enabled" ? "enabled" : DEFAULT_SETTINGS.notifications,
      language:
        parsed.language && parsed.language in languageLabels
          ? parsed.language
          : DEFAULT_SETTINGS.language,
      textSize:
        parsed.textSize && parsed.textSize in textSizeValues
          ? parsed.textSize
          : DEFAULT_SETTINGS.textSize,
      highContrast: Boolean(parsed.highContrast),
      reducedMotion: Boolean(parsed.reducedMotion),
    };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

function applySettingsToDocument(settings: UserSettings) {
  if (typeof document === "undefined") return;

  document.documentElement.lang = settings.language;
  document.documentElement.style.setProperty("--font-size", textSizeValues[settings.textSize]);
  document.documentElement.classList.toggle("ogen-high-contrast", settings.highContrast);
  document.documentElement.classList.toggle("ogen-reduced-motion", settings.reducedMotion);
}

function permissionSummary(
  preference: NotificationPreference,
  browserPermission: NotificationPermission | "unsupported",
) {
  if (browserPermission === "unsupported") {
    return "Not supported on this device";
  }
  if (browserPermission === "denied") {
    return "Blocked in browser settings";
  }
  if (preference === "enabled" && browserPermission === "granted") {
    return "Enabled";
  }
  return "Off";
}

export function Settings() {
  const [showGuide, setShowGuide] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [activeSheet, setActiveSheet] = useState<SheetKey>(null);
  const [settings, setSettings] = useState<UserSettings>(DEFAULT_SETTINGS);
  const [notificationPermission, setNotificationPermission] = useState<NotificationPermission | "unsupported">("unsupported");

  useEffect(() => {
    setIsAdmin(isAdminMode());
    const stored = readStoredSettings();
    setSettings(stored);
    applySettingsToDocument(stored);

    if (typeof window !== "undefined" && "Notification" in window) {
      setNotificationPermission(Notification.permission);
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings));
    applySettingsToDocument(settings);
  }, [settings]);

  const settingsSections = useMemo(
    () => [
      {
        title: "Preferences",
        items: [
          {
            icon: Bell,
            label: "Notifications",
            value: permissionSummary(settings.notifications, notificationPermission),
            action: "notifications" as const,
          },
          {
            icon: Globe,
            label: "Language",
            value: languageLabels[settings.language],
            action: "language" as const,
          },
          {
            icon: Accessibility,
            label: "Accessibility",
            value:
              settings.textSize === "default" && !settings.highContrast && !settings.reducedMotion
                ? "Standard"
                : `${settings.textSize === "default" ? "Readable" : settings.textSize} text`,
            action: "accessibility" as const,
          },
        ],
      },
      {
        title: "Information",
        items: [
          { icon: Info, label: "About Ogen", value: "Version 1.0.0", action: "about" as const },
          { icon: Shield, label: "Privacy Policy", action: "privacy" as const },
          { icon: HelpCircle, label: "Help & Support", action: "showGuide" as const },
        ],
      },
    ],
    [notificationPermission, settings],
  );

  const toggleAdmin = () => {
    const nextValue = !isAdmin;
    setIsAdmin(nextValue);
    setAdminMode(nextValue);
  };

  const handleNotifications = async () => {
    if (typeof window === "undefined" || !("Notification" in window)) {
      setNotificationPermission("unsupported");
      return;
    }

    if (Notification.permission === "granted") {
      setSettings((current) => ({
        ...current,
        notifications: current.notifications === "enabled" ? "disabled" : "enabled",
      }));
      setNotificationPermission(Notification.permission);
      return;
    }

    if (Notification.permission === "denied") {
      setNotificationPermission("denied");
      return;
    }

    const permission = await Notification.requestPermission();
    setNotificationPermission(permission);
    setSettings((current) => ({
      ...current,
      notifications: permission === "granted" ? "enabled" : "disabled",
    }));
  };

  const handleItemClick = (action?: SheetKey | "showGuide") => {
    if (action === "showGuide") {
      setShowGuide(true);
      return;
    }
    setActiveSheet(action ?? null);
  };

  return (
    <div className="min-h-screen bg-background pb-20">
      <HamburgerMenu />
      <div className="max-w-screen-sm mx-auto">
        <header className="px-20 pt-8 pb-6 text-center">
          <div className="mb-4 flex items-center justify-center">
            <img src={ogenLogo} alt="Ogen" className="h-10 w-auto" />
          </div>
          <h1 className="text-2xl font-bold">Settings</h1>
        </header>

        <div className="space-y-6 px-4">
          <motion.section
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            className="rounded-2xl border border-border bg-card p-4"
          >
            <button
              type="button"
              onClick={toggleAdmin}
              className="flex w-full items-center gap-4 text-left"
              aria-pressed={isAdmin}
            >
              <div className="flex h-10 w-10 flex-shrink-0 items-center justify-center">
                <Wrench className="h-6 w-6 text-primary" />
              </div>
              <div className="flex-1">
                <p className="font-semibold">Admin mode</p>
                <p className="text-sm text-muted-foreground">
                  {isAdmin ? "Floor setup tools are available." : "Floor setup tools are hidden."}
                </p>
              </div>
              <span
                className={`h-7 w-12 rounded-full p-1 transition-colors ${
                  isAdmin ? "bg-primary" : "bg-muted"
                }`}
                aria-hidden="true"
              >
                <span
                  className={`block h-5 w-5 rounded-full bg-card shadow-sm transition-transform ${
                    isAdmin ? "translate-x-5" : "translate-x-0"
                  }`}
                />
              </span>
            </button>
          </motion.section>

          {settingsSections.map((section, sectionIndex) => (
            <motion.div
              key={section.title}
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: sectionIndex * 0.1 }}
              className="space-y-2"
            >
              <h2 className="mb-3 px-2 text-sm font-semibold text-muted-foreground">
                {section.title}
              </h2>
              <div className="overflow-hidden rounded-2xl border border-border bg-card">
                {section.items.map((item, itemIndex) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.label}
                      onClick={() => handleItemClick(item.action)}
                      className={`flex w-full items-center gap-4 p-4 transition-colors hover:bg-accent ${
                        itemIndex !== section.items.length - 1 ? "border-b border-border" : ""
                      }`}
                    >
                      <div className="flex h-10 w-10 flex-shrink-0 items-center justify-center">
                        <Icon className="h-6 w-6 text-primary" />
                      </div>
                      <div className="flex-1 text-left">
                        <p className="font-semibold">{item.label}</p>
                        {item.value ? <p className="text-sm text-muted-foreground">{item.value}</p> : null}
                      </div>
                      <ChevronRight className="h-5 w-5 flex-shrink-0 text-muted-foreground" />
                    </button>
                  );
                })}
              </div>
            </motion.div>
          ))}

          <div className="pb-4 pt-8 text-center text-sm text-muted-foreground">
            <p>Ogen</p>
            <p className="mt-1">Clear guidance inside familiar places</p>
            <p className="mt-4 text-xs">© 2026 Ogen. All rights reserved.</p>
          </div>
        </div>
      </div>

      <QuickStartGuide isOpen={showGuide} onClose={() => setShowGuide(false)} />

      <BottomSheet
        isOpen={activeSheet === "notifications"}
        onClose={() => setActiveSheet(null)}
        title="Notifications"
      >
        <div className="space-y-4">
          <p className="text-sm text-muted-foreground">
            Let Ogen send guidance reminders and floor setup updates when your browser supports notifications.
          </p>
          <button
            type="button"
            onClick={handleNotifications}
            className="flex w-full items-center justify-between rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:bg-accent"
          >
            <div>
              <p className="font-semibold">Browser notifications</p>
              <p className="text-sm text-muted-foreground">
                {permissionSummary(settings.notifications, notificationPermission)}
              </p>
            </div>
            <span
              className={`h-7 w-12 rounded-full p-1 transition-colors ${
                settings.notifications === "enabled" && notificationPermission === "granted"
                  ? "bg-primary"
                  : "bg-muted"
              }`}
              aria-hidden="true"
            >
              <span
                className={`block h-5 w-5 rounded-full bg-card shadow-sm transition-transform ${
                  settings.notifications === "enabled" && notificationPermission === "granted"
                    ? "translate-x-5"
                    : "translate-x-0"
                }`}
              />
            </span>
          </button>
          {notificationPermission === "denied" ? (
            <p className="rounded-xl border border-border bg-accent p-3 text-sm text-foreground">
              Notifications are blocked by the browser. You can re-enable them from the site permissions in your browser settings.
            </p>
          ) : null}
        </div>
      </BottomSheet>

      <BottomSheet
        isOpen={activeSheet === "language"}
        onClose={() => setActiveSheet(null)}
        title="Language"
      >
        <div className="space-y-2">
          <p className="pb-2 text-sm text-muted-foreground">
            Save your preferred interface language. Ogen will use this preference as the product gains more translated content.
          </p>
          {(Object.entries(languageLabels) as Array<[LanguagePreference, string]>).map(([code, label]) => (
            <button
              key={code}
              type="button"
              onClick={() => setSettings((current) => ({ ...current, language: code }))}
              className={`flex w-full items-center justify-between rounded-2xl border p-4 text-left transition-colors ${
                settings.language === code
                  ? "border-primary bg-accent"
                  : "border-border bg-card hover:bg-accent"
              }`}
            >
              <div>
                <p className="font-semibold">{label}</p>
                <p className="text-sm text-muted-foreground">{code.toUpperCase()}</p>
              </div>
              {settings.language === code ? <Check className="h-5 w-5 text-primary" /> : null}
            </button>
          ))}
        </div>
      </BottomSheet>

      <BottomSheet
        isOpen={activeSheet === "accessibility"}
        onClose={() => setActiveSheet(null)}
        title="Accessibility"
      >
        <div className="space-y-5">
          <div className="space-y-2">
            <p className="text-sm font-semibold">Text size</p>
            <div className="grid grid-cols-3 gap-2">
              {(["default", "large", "largest"] as TextSizePreference[]).map((size) => (
                <button
                  key={size}
                  type="button"
                  onClick={() => setSettings((current) => ({ ...current, textSize: size }))}
                  className={`rounded-2xl border px-3 py-3 text-sm font-semibold transition-colors ${
                    settings.textSize === size
                      ? "border-primary bg-accent"
                      : "border-border bg-card hover:bg-accent"
                  }`}
                >
                  {size === "default" ? "Default" : size === "large" ? "Large" : "Largest"}
                </button>
              ))}
            </div>
          </div>

          <button
            type="button"
            onClick={() => setSettings((current) => ({ ...current, highContrast: !current.highContrast }))}
            className="flex w-full items-center justify-between rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:bg-accent"
          >
            <div>
              <p className="font-semibold">High contrast</p>
              <p className="text-sm text-muted-foreground">
                Increase contrast across the interface for clearer separation.
              </p>
            </div>
            <span
              className={`h-7 w-12 rounded-full p-1 transition-colors ${
                settings.highContrast ? "bg-primary" : "bg-muted"
              }`}
              aria-hidden="true"
            >
              <span
                className={`block h-5 w-5 rounded-full bg-card shadow-sm transition-transform ${
                  settings.highContrast ? "translate-x-5" : "translate-x-0"
                }`}
              />
            </span>
          </button>

          <button
            type="button"
            onClick={() => setSettings((current) => ({ ...current, reducedMotion: !current.reducedMotion }))}
            className="flex w-full items-center justify-between rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:bg-accent"
          >
            <div>
              <p className="font-semibold">Reduced motion</p>
              <p className="text-sm text-muted-foreground">
                Minimize transitions and motion effects across the app.
              </p>
            </div>
            <span
              className={`h-7 w-12 rounded-full p-1 transition-colors ${
                settings.reducedMotion ? "bg-primary" : "bg-muted"
              }`}
              aria-hidden="true"
            >
              <span
                className={`block h-5 w-5 rounded-full bg-card shadow-sm transition-transform ${
                  settings.reducedMotion ? "translate-x-5" : "translate-x-0"
                }`}
              />
            </span>
          </button>
        </div>
      </BottomSheet>

      <BottomSheet
        isOpen={activeSheet === "about"}
        onClose={() => setActiveSheet(null)}
        title="About Ogen"
      >
        <div className="space-y-4">
          <p className="text-sm text-muted-foreground">
            Ogen helps people orient themselves inside familiar buildings by turning floor maps, guide points, and step-by-step navigation into a simple mobile experience.
          </p>
          <div className="rounded-2xl border border-border bg-card p-4">
            <p className="font-semibold">Version</p>
            <p className="text-sm text-muted-foreground">1.0.0</p>
          </div>
          <div className="rounded-2xl border border-border bg-card p-4">
            <p className="font-semibold">What Ogen focuses on</p>
            <p className="mt-2 text-sm text-muted-foreground">
              Clear place selection, reliable indoor localization, and one-step-at-a-time guidance that uses familiar room and corridor cues.
            </p>
          </div>
        </div>
      </BottomSheet>

      <BottomSheet
        isOpen={activeSheet === "privacy"}
        onClose={() => setActiveSheet(null)}
        title="Privacy Policy"
      >
        <div className="space-y-4 text-sm text-muted-foreground">
          <p>
            Ogen stores your local app preferences on this device, such as the tutorial state, selected floor, admin mode, and accessibility settings.
          </p>
          <p>
            Photos uploaded for localization or floor setup are sent only when you actively choose to submit them. They are used to support indoor guidance and floor creation features.
          </p>
          <p>
            Ogen does not use hidden background tracking. Any future notification or language preferences remain under your control in Settings.
          </p>
          <p>
            If this product is deployed in a production environment, the final privacy policy should be updated to reflect the exact storage, retention, and sharing practices of that deployment.
          </p>
        </div>
      </BottomSheet>
    </div>
  );
}
