import { Link, useNavigate } from "react-router-dom";

export function TopBar({ showBack = false }: { showBack?: boolean }) {
  const navigate = useNavigate();
  return (
    <header className="sticky top-0 z-40 h-12 bg-page/95 backdrop-blur-sm border-b border-border flex items-center px-4 md:px-8">
      <div className="flex items-center gap-4">
        {showBack && (
          <button onClick={() => navigate(-1)}
            className="text-text-secondary hover:text-accent transition-colors font-body text-[13px]">
            ← 返回
          </button>
        )}
        <Link to="/" className="font-display text-[16px] text-text-primary tracking-wider no-underline">
          PaperAgent
        </Link>
      </div>
      <div className="ml-auto flex items-center gap-3">
        <Link to="/subscriptions" className="text-[13px] text-text-secondary hover:text-accent transition-colors font-body">
          订阅
        </Link>
        <Link to="/settings" className="text-[13px] text-text-secondary hover:text-accent transition-colors font-body">
          设置
        </Link>
        {/* Dark mode toggle */}
        <button onClick={() => document.documentElement.classList.toggle("dark")}
          className="text-[13px] text-text-tertiary hover:text-text-primary transition-colors ml-1">
          {typeof window !== "undefined" && document.documentElement.classList.contains("dark") ? "☀" : "☾"}
        </button>
      </div>
    </header>
  );
}
