import { useState, useEffect, useCallback, useRef } from "react";
import { api } from "../lib/api";
import type { Recommendation } from "../lib/types";

export function useRecommend(limit = 20) {
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Guards against setState after unmount and stale async races.
  const cancelledRef = useRef(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const recs = await api.getRecommendations(limit);
      if (cancelledRef.current) return;
      setRecommendations(recs);
    } catch (e) {
      if (cancelledRef.current) return;
      setError(e instanceof Error ? e.message : "加载推荐失败");
    } finally {
      if (!cancelledRef.current) setLoading(false);
    }
  }, [limit]);

  useEffect(() => {
    cancelledRef.current = false;
    void load();
    return () => { cancelledRef.current = true; };
  }, [load]);

  return { recommendations, loading, error, refresh: load };
}
