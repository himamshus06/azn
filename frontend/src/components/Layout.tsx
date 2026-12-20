import { useState } from "react";
import {
  BarChart3,
  Boxes,
  ClipboardList,
  GitMerge,
  LayoutDashboard,
  MapPin,
  Menu,
  Truck,
  X,
} from "lucide-react";

export type PageId =
  | "dashboard"
  | "collection-points"
  | "inventory"
  | "requests"
  | "matching"
  | "deliveries"
  | "impact";

export interface NavItem {
  id: PageId;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

export const NAV_ITEMS: NavItem[] = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { id: "collection-points", label: "Collection Points", icon: MapPin },
  { id: "inventory", label: "Inventory", icon: Boxes },
  { id: "requests", label: "Shelter Requests", icon: ClipboardList },
  { id: "matching", label: "Smart Matching", icon: GitMerge },
  { id: "deliveries", label: "Volunteer Deliveries", icon: Truck },
  { id: "impact", label: "Impact & Statistics", icon: BarChart3 },
];

interface LayoutProps {
  activePage: PageId;
  onNavigate: (page: PageId) => void;
  children: React.ReactNode;
}

function BrandMark() {
  return (
    <div className="flex items-center gap-2.5">
      <div
        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg"
        style={{ backgroundColor: "var(--forest)", color: "var(--bg-surface)" }}
        aria-hidden="true"
      >
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 3v18" />
          <path d="M4 11c2.5 0 4.5-2 8-2s5.5 2 8 2" />
          <path d="M5 17c2.2 0 4-1.5 7-1.5s4.8 1.5 7 1.5" />
        </svg>
      </div>
      <div className="min-w-0">
        <p
          className="font-display text-lg font-semibold leading-none"
          style={{ color: "var(--ink-primary)" }}
        >
          Warmth Relay
        </p>
        <p className="mt-0.5 text-xs" style={{ color: "var(--ink-muted)" }}>
          Winter supply coordination
        </p>
      </div>
    </div>
  );
}

export function Layout({ activePage, onNavigate, children }: LayoutProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const handleSelect = (page: PageId) => {
    onNavigate(page);
    setMobileOpen(false);
  };

  return (
    <div className="min-h-screen lg:flex" style={{ backgroundColor: "var(--bg-cream)" }}>
      {/* Desktop sidebar */}
      <aside
        className="hidden lg:flex lg:w-64 lg:shrink-0 lg:flex-col lg:border-r lg:sticky lg:top-0 lg:h-screen"
        style={{
          backgroundColor: "var(--bg-sidebar)",
          borderColor: "var(--border-warm)",
        }}
      >
        <div className="border-b px-5 py-5" style={{ borderColor: "var(--border-warm)" }}>
          <BrandMark />
        </div>
        <nav className="flex-1 space-y-1 px-3 py-4" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = item.id === activePage;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleSelect(item.id)}
                className="flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm font-medium transition-colors"
                style={{
                  backgroundColor: active ? "var(--forest)" : "transparent",
                  color: active ? "var(--bg-surface)" : "var(--ink-secondary)",
                }}
                aria-current={active ? "page" : undefined}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>
        <div
          className="border-t px-5 py-4 text-xs"
          style={{ borderColor: "var(--border-warm)", color: "var(--ink-muted)" }}
        >
          <p className="font-medium" style={{ color: "var(--ink-secondary)" }}>
            AWS Winter Hacks 2026
          </p>
          <p className="mt-0.5 leading-relaxed">
            Turning scattered winter donations into coordinated warmth.
          </p>
        </div>
      </aside>

      {/* Mobile header */}
      <header
        className="sticky top-0 z-30 flex items-center justify-between border-b px-4 py-3 lg:hidden"
        style={{
          backgroundColor: "var(--bg-sidebar)",
          borderColor: "var(--border-warm)",
        }}
      >
        <BrandMark />
        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          className="rounded-lg border p-2"
          style={{
            backgroundColor: "var(--bg-surface)",
            borderColor: "var(--border-warm)",
            color: "var(--ink-primary)",
          }}
          aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </header>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div
            className="fixed inset-0 bg-[#1f2421]/30"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <nav
            className="relative z-10 flex h-full w-72 max-w-[85vw] flex-col border-r p-4"
            style={{
              backgroundColor: "var(--bg-sidebar)",
              borderColor: "var(--border-warm)",
            }}
            aria-label="Mobile navigation"
          >
            <div className="mb-4 flex items-center justify-between border-b pb-4" style={{ borderColor: "var(--border-warm)" }}>
              <BrandMark />
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                className="rounded p-1.5"
                style={{ color: "var(--ink-secondary)" }}
                aria-label="Close navigation menu"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-1">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = item.id === activePage;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleSelect(item.id)}
                    className="flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm font-medium"
                    style={{
                      backgroundColor: active ? "var(--forest)" : "transparent",
                      color: active ? "var(--bg-surface)" : "var(--ink-secondary)",
                    }}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </div>
          </nav>
        </div>
      )}

      {/* Main content area */}
      <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-10 lg:py-8">
        <div className="mx-auto w-full max-w-[1200px]">{children}</div>
      </main>
    </div>
  );
}
