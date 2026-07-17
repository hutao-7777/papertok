import { BrowserRouter, Routes, Route } from "react-router-dom";
import { ToastProvider } from "./components/shared/Toast";
import { Layout } from "./components/layout/Layout";
import { Home } from "./pages/Home";
import { SearchResults } from "./pages/SearchResults";
import { PaperDetail } from "./pages/PaperDetail";
import { Settings } from "./pages/Settings";
import { Subscriptions } from "./pages/Subscriptions";
import "./styles/globals.css";

export default function App() {
  return (
    <ToastProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<Home />} />
            <Route path="/search" element={<SearchResults />} />
            <Route path="/paper/:arxivId" element={<PaperDetail />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/subscriptions" element={<Subscriptions />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  );
}
