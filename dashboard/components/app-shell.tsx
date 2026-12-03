import type { ReactNode } from "react";
import { ThemeToggle } from "./theme-toggle";

const REPOSITORY_URL = "https://github.com/furqaniq/psx-mcp-harness";

export type ShellSection = "status" | "agent";

interface AppShellProps {
  active: ShellSection;
  topbarMeta?: ReactNode;
  sideStatus?: {
    tone: "ok" | "bad" | "neutral";
    label: string;
  };
  sideMeta?: string;
  children: ReactNode;
}

const NAV = [
  {
    id: "status" as const,
    href: "/",
    label: "Status",
    icon: (
      <>
        <rect x="3.5" y="3.5" width="7" height="7" rx="1" />
        <rect x="13.5" y="3.5" width="7" height="7" rx="1" />
        <rect x="3.5" y="13.5" width="7" height="7" rx="1" />
        <rect x="13.5" y="13.5" width="7" height="7" rx="1" />
      </>
    ),
  },
  {
    id: "agent" as const,
    href: "/agent",
    label: "PSX Agent",
    icon: (
      <>
        <rect x="3" y="4.5" width="18" height="15" rx="2" />
        <path d="M7 9.5l3 2.5-3 2.5M12.5 15h4" />
      </>
    ),
  },
];

export function AppShell({
  active,
  topbarMeta,
  sideStatus,
  sideMeta,
  children,
}: AppShellProps) {
  const current = NAV.find((item) => item.id === active) ?? NAV[0];

  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <div className="app">
        <aside className="sidebar">
          <div className="brand">
            <span className="mark" aria-hidden="true">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="#f2ede3"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <polyline points="3.5,17 9,11 13,14 20.5,6" />
                <circle cx="20.5" cy="6" r="1.4" fill="#f2ede3" stroke="none" />
              </svg>
            </span>
            <span className="brand__text">
              <strong>PSX MCP Harness</strong>
              <span>market data, observed</span>
            </span>
          </div>

          <nav className="nav" aria-label="Primary">
            {NAV.map((item) => (
              <a
                key={item.id}
                href={item.href}
                aria-current={item.id === active ? "page" : undefined}
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.6"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  {item.icon}
                </svg>
                <span>{item.label}</span>
              </a>
            ))}
          </nav>

          <div className="side-foot">
            {sideStatus ? (
              <div className="status-row">
                <span
                  className={`dot dot--${sideStatus.tone}`}
                  aria-hidden="true"
                />
                <span>{sideStatus.label}</span>
              </div>
            ) : null}
            {sideMeta ? <div className="side-meta">{sideMeta}</div> : null}
            <a className="side-link" href={REPOSITORY_URL}>
              Repository
            </a>
          </div>
        </aside>

        <div className="main">
          <header className="topbar">
            <div className="topbar__title">
              <span>PSX MCP Harness</span>
              <span className="crumb-sep">/</span>
              <span className="here">{current.label}</span>
            </div>
            <div className="topbar__meta">
              {topbarMeta}
              <ThemeToggle />
            </div>
          </header>

          <main className="content" id="main">
            {children}
          </main>
        </div>
      </div>
    </>
  );
}
