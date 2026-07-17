import { useCallback, useEffect, useState } from "react";

export function useIntersectionObserver(options?: IntersectionObserverInit) {
  // Callback ref + state: re-runs observation when the element actually mounts,
  // fixing the case where ref.current is null on the first effect run
  // (e.g. conditional rendering).
  const [element, setElement] = useState<HTMLElement | null>(null);
  const [isIntersecting, setIsIntersecting] = useState(false);
  const ref = useCallback((el: HTMLElement | null) => setElement(el), []);

  const threshold = options?.threshold;
  const root = options?.root;
  const rootMargin = options?.rootMargin;

  useEffect(() => {
    if (!element) return;

    const observer = new IntersectionObserver(([entry]) => {
      setIsIntersecting(entry.isIntersecting);
    }, { threshold: threshold ?? 0.1, root: root ?? null, rootMargin });

    observer.observe(element);
    return () => observer.disconnect();
  }, [element, threshold, root, rootMargin]);

  return { ref, isIntersecting };
}
