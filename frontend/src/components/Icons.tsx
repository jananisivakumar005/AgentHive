/**
 * Lightweight, cohesive 1.6px-stroke SVG icon set (no external dependency).
 */
interface IconProps {
  className?: string;
}

const svg = (className = "size-4 shrink-0") => ({
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.75,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  className,
  "aria-hidden": true,
});

export const IconTasks = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M9 6h11M9 12h11M9 18h11" />
    <path d="M4 6h.01M4 12h.01M4 18h.01" strokeWidth="2.5" />
  </svg>
);

export const IconPlus = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M12 5v14M5 12h14" />
  </svg>
);

export const IconShieldCheck = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6l7-3z" />
    <path d="M9 12l2 2 4-4" />
  </svg>
);

export const IconDatabase = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <ellipse cx="12" cy="5" rx="8" ry="3" />
    <path d="M4 5v14c0 1.66 3.58 3 8 3s8-1.34 8-3V5" />
    <path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3" />
  </svg>
);

export const IconBarChart = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M4 20h16" />
    <path d="M7 20v-7M12 20V5M17 20v-11" />
  </svg>
);

export const IconFlask = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M9 3h6M10 3v5.5L5.2 17a2.5 2.5 0 0 0 2.2 3.7h9.2a2.5 2.5 0 0 0 2.2-3.7L14 8.5V3" />
    <path d="M7.5 14h9" />
  </svg>
);

export const IconGitBranch = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <circle cx="6" cy="6" r="2.5" />
    <circle cx="6" cy="18" r="2.5" />
    <circle cx="18" cy="8" r="2.5" />
    <path d="M6 8.5v7M18 10.5c0 4-6 3-10 5.5" />
  </svg>
);

export const IconLogOut = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
    <path d="M16 17l5-5-5-5M21 12H9" />
  </svg>
);

export const IconMenu = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M4 7h16M4 12h16M4 17h16" />
  </svg>
);

export const IconX = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M18 6L6 18M6 6l12 12" />
  </svg>
);

export const IconArrowLeft = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M19 12H5M11 6l-6 6 6 6" />
  </svg>
);

export const IconDownload = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M12 3v12m0 0l-4-4m4 4l4-4M4 19h16" />
  </svg>
);

export const IconUpload = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M12 15V3m0 0L8 7m4-4l4 4M4 19h16" />
  </svg>
);

export const IconSearch = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <circle cx="11" cy="11" r="7" />
    <path d="M20 20l-3.5-3.5" />
  </svg>
);

export const IconClock = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 7v5l3 2" />
  </svg>
);

export const IconAlertTriangle = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />
    <path d="M12 9v4M12 17h.01" />
  </svg>
);

export const IconTrash = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M3 6h18M8 6V4h8v2M6 6l1 14a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-14" />
  </svg>
);

export const IconFile = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
    <path d="M14 2v6h6" />
  </svg>
);

export const IconCheck = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M20 6L9 17l-5-5" />
  </svg>
);

export const IconSpark = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3z" />
  </svg>
);

export const IconStop = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <rect x="6" y="6" width="12" height="12" rx="1.5" />
  </svg>
);

export const IconLock = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <rect x="4" y="11" width="16" height="10" rx="2" />
    <path d="M8 11V7a4 4 0 0 1 8 0v4" />
  </svg>
);

export const IconActivity = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M3 12h4l3-7 4 14 3-7h4" />
  </svg>
);

export const IconChevronRight = ({ className }: IconProps) => (
  <svg {...svg(className)}>
    <path d="M9 18l6-6-6-6" />
  </svg>
);
