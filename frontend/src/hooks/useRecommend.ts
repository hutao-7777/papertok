import { useState, useEffect, useCallback } from "react";
import { api } from "../lib/api";
import type { Recommendation } from "../lib/types";

export function useRecommend(limit = 20) {
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getRecommendations(limit);
      setRecommendations(res.recommendations);
    } catch (e) {
      console.error("Failed to load recommendations:", e);
    } finally {
      setLoading(false);
    }
  }, [limit]);

  useEffect(() => { void load(); }, [load]);

  return { recommendations, loading, refresh: load };
}
