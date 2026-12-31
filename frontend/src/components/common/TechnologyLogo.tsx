import { TECHNOLOGY_REGISTRY, type TechnologyId } from "../../config/technology-logos";

export type LogoSize = "xs" | "sm" | "md" | "lg";

interface TechnologyLogoProps {
  technology: TechnologyId | string;
  size?: LogoSize;
  showLabel?: boolean;
  tooltip?: string;
  className?: string;
}

const SIZE_MAP: Record<LogoSize, { box: string; icon: number; text: string }> = {
  xs: { box: "h-4 w-4 rounded", icon: 11, text: "text-[9px]" },
  sm: { box: "h-5 w-5 rounded-md", icon: 13, text: "text-[10px]" },
  md: { box: "h-7 w-7 rounded-lg", icon: 16, text: "text-[11px]" },
  lg: { box: "h-9 w-9 rounded-xl", icon: 20, text: "text-xs" },
};

function renderVectorMark(id: TechnologyId, size: number, color: string) {
  switch (id) {
    case "windows":
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill={color} aria-hidden="true">
          <path d="M3 5.5L10.5 4.4V11.5H3V5.5ZM11.5 4.2L21 2.8V11.5H11.5V4.2ZM3 12.5H10.5V19.6L3 18.5V12.5ZM11.5 12.5H21V21.2L11.5 19.8V12.5Z" />
        </svg>
      );
    case "ubuntu":
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2.2" aria-hidden="true">
          <circle cx="12" cy="12" r="6" />
          <circle cx="12" cy="4" r="1.5" fill={color} stroke="none" />
          <circle cx="5" cy="16" r="1.5" fill={color} stroke="none" />
          <circle cx="19" cy="16" r="1.5" fill={color} stroke="none" />
        </svg>
      );
    case "debian":
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2.2" strokeLinecap="round" aria-hidden="true">
          <path d="M12 4a8 8 0 1 0 7 4.2" />
          <path d="M12 8a4 4 0 1 0 3.5 2.1" />
        </svg>
      );
    case "ansible":
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M8.5 16.5L12 7.5l3.5 9" />
          <path d="M9.8 13.5l4.4 2.2" />
        </svg>
      );
    case "zabbix":
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="3" y="3" width="18" height="18" rx="3" />
          <path d="M8 8h8l-8 8h8" />
        </svg>
      );
    default:
      return null;
  }
}

export function TechnologyLogo({
  technology,
  size = "sm",
  showLabel = false,
  tooltip,
  className = "",
}: TechnologyLogoProps) {
  const key = (technology in TECHNOLOGY_REGISTRY ? technology : "server") as TechnologyId;
  const meta = TECHNOLOGY_REGISTRY[key];
  const dims = SIZE_MAP[size];
  const vector = renderVectorMark(key, dims.icon, meta.color);
  const title = tooltip || meta.name;

  return (
    <span
      className={`inline-flex items-center gap-1.5 shrink-0 ${className}`}
      title={title}
      aria-label={title}
    >
      <span
        className={`${dims.box} inline-flex items-center justify-center border border-nx bg-nx-subtle shrink-0 font-bold tracking-tight`}
        style={{ color: meta.color }}
      >
        {vector || <span className={dims.text}>{meta.badgeText}</span>}
      </span>
      {showLabel && (
        <span className="text-xs font-medium text-nx-text truncate">{meta.name}</span>
      )}
    </span>
  );
}
