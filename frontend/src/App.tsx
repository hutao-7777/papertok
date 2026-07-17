import { Routes, Route, useNavigate } from "react-router-dom";
import { ToastProvider } from "./components/shared/Toast";
import { EmptyState } from "./components/shared/EmptyState";
import { Layout } from "./components/layout/Layout";
import { Home } from "./pages/Home";
import { SearchResults } from "./pages/SearchResults";
import { PaperDetail } from "./pages/PaperDetail";
import { Settings } from "./pages/Settings";
import { Subscriptions } from "./pages/Subscriptions";
import "./styles/globals.css";

function NotFound() {
  const navigate = useNavigate();
  return (
    <EmptyState
      icon="🧭"
      message="页面不存在（404）。您访问的地址可能有误，或页面已被移除。"
      action={{ label: "返回首页", onClick: () => navigate("/") }}
    />
  );
}

export default function App() {
  return (
    <ToastProvider>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Home />} />
          <Route path="/search" element={<SearchResults />} />
          <Route path="/paper/:arxivId" element={<PaperDetail />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/subscriptions" element={<Subscriptions />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </ToastProvider>
  );
}
