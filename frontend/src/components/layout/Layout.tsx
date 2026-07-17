import { Outlet } from "react-router-dom";
import { TopBar } from "./TopBar";

export function Layout() {
  return (
    <div className="min-h-screen bg-page">
      <TopBar />
      <main>
        <Outlet />
      </main>
    </div>
  );
}
