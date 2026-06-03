interface IconProps {
  className?: string;
}

export function HomeIcon({ className = "" }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M4 10.6 12 4l8 6.6v8.1a1.3 1.3 0 0 1-1.3 1.3h-4.2v-5.4h-5V20H5.3A1.3 1.3 0 0 1 4 18.7v-8.1Z" />
    </svg>
  );
}

export function LocateIcon({ className = "" }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M12 21s6.2-5.2 6.2-10.6A6.2 6.2 0 0 0 5.8 10.4C5.8 15.8 12 21 12 21Z" />
      <path d="M12 13.2a2.8 2.8 0 1 0 0-5.6 2.8 2.8 0 0 0 0 5.6Z" className="icon-cutout" />
    </svg>
  );
}

export function RouteIcon({ className = "" }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M7 19a3 3 0 1 1 2.7-4.3h4.1a2.7 2.7 0 0 0 0-5.4H10.2A3 3 0 1 1 10.2 7h3.6a5 5 0 1 1 0 10H9.7A3 3 0 0 1 7 19Z" />
    </svg>
  );
}

export function SettingsIcon({ className = "" }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M10.9 3h2.2l.6 2.4a7.2 7.2 0 0 1 1.4.6l2.2-1.2 1.6 1.6-1.2 2.2c.3.5.5.9.6 1.4l2.4.6v2.2l-2.4.6a7.2 7.2 0 0 1-.6 1.4l1.2 2.2-1.6 1.6-2.2-1.2c-.5.3-.9.5-1.4.6l-.6 2.4h-2.2l-.6-2.4a7.2 7.2 0 0 1-1.4-.6l-2.2 1.2-1.6-1.6 1.2-2.2a7.2 7.2 0 0 1-.6-1.4l-2.4-.6v-2.2l2.4-.6c.1-.5.3-.9.6-1.4L5.1 6.4l1.6-1.6L8.9 6c.5-.3.9-.5 1.4-.6l.6-2.4Zm1.1 11.8a2.8 2.8 0 1 0 0-5.6 2.8 2.8 0 0 0 0 5.6Z" />
    </svg>
  );
}

export function CameraIcon({ className = "" }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M8.4 5.2 9.8 3h4.4l1.4 2.2h2.7A2.7 2.7 0 0 1 21 7.9v9.4a2.7 2.7 0 0 1-2.7 2.7H5.7A2.7 2.7 0 0 1 3 17.3V7.9a2.7 2.7 0 0 1 2.7-2.7h2.7Zm3.6 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z" />
      <path d="M12 14a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6Z" className="icon-cutout" />
    </svg>
  );
}
