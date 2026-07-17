import { useState, useEffect } from "react";

export function ScrollToTop() {
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const handler = () => setVisible(window.scrollY > 400);
    window.addEventListener("scroll", handler, { passive: true });
    return () => window.removeEventListener("scroll", handler);
  }, []);

  if (!visible) return null;

  return (
    <button
      onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
      className="fixed bottom-6 right-6 z-40 w-10 h-10 rounded-full
                 bg-accent/80 hover:bg-accent text-white
                 flex items-center justify-center
                 shadow-md hover:shadow-lg transition-all duration-200
                 text-[16px]"
      aria-label="回到顶部"
    >
      ↑
    </button>
  );
}
