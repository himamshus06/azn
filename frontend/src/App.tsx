import { useCallback, useEffect, useState } from "react";
import { Layout, type PageId } from "./components/Layout";
import { ToastBanner, type ToastMessage } from "./components/Toast";
import { CollectionPointsPage } from "./pages/CollectionPointsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { ImpactPage } from "./pages/ImpactPage";
import { InventoryPage } from "./pages/InventoryPage";
import { ShelterRequestsPage } from "./pages/ShelterRequestsPage";
import { SmartMatchingPage } from "./pages/SmartMatchingPage";
import { VolunteerDeliveriesPage } from "./pages/VolunteerDeliveriesPage";

const VALID_PAGES: PageId[] = [
  "dashboard",
  "collection-points",
  "inventory",
  "requests",
  "matching",
  "deliveries",
  "impact",
];

function pageFromHash(): PageId {
  const raw = window.location.hash.replace(/^#\/?/, "");
  return VALID_PAGES.includes(raw as PageId) ? (raw as PageId) : "dashboard";
}

export function App() {
  const [activePage, setActivePage] = useState<PageId>(pageFromHash);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  useEffect(() => {
    const onHash = () => setActivePage(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const navigate = useCallback((page: PageId) => {
    setActivePage(page);
    window.location.hash = page === "dashboard" ? "" : `#/${page}`;
    window.scrollTo({ top: 0, behavior: "auto" });
  }, []);

  const notify = useCallback((kind: "success" | "error", text: string) => {
    const id = Date.now();
    setToast({ id, kind, text });
    window.setTimeout(() => {
      setToast((current) => (current && current.id === id ? null : current));
    }, 4500);
  }, []);

  return (
    <Layout activePage={activePage} onNavigate={navigate}>
      {activePage === "dashboard" && (
        <DashboardPage onNavigate={navigate} onNotify={notify} />
      )}
      {activePage === "collection-points" && (
        <CollectionPointsPage onNotify={notify} />
      )}
      {activePage === "inventory" && <InventoryPage onNotify={notify} />}
      {activePage === "requests" && <ShelterRequestsPage onNotify={notify} />}
      {activePage === "matching" && (
        <SmartMatchingPage onNavigate={navigate} onNotify={notify} />
      )}
      {activePage === "deliveries" && (
        <VolunteerDeliveriesPage onNotify={notify} />
      )}
      {activePage === "impact" && <ImpactPage />}

      <ToastBanner toast={toast} onDismiss={() => setToast(null)} />
    </Layout>
  );
}

export default App;
