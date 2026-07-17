import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import type { Subscription } from "../lib/types";
import { Button } from "../components/shared/Button";
import { EmptyState } from "../components/shared/EmptyState";
import { Modal } from "../components/shared/Modal";

export function Subscriptions() {
  const navigate = useNavigate();
  const [subs, setSubs] = useState<Subscription[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [keywords, setKeywords] = useState("");
  const [loading, setLoading] = useState(true);

  const load = async () => {
    try {
      setSubs(await api.getSubscriptions());
    } catch {
      /* ok */
    }
    setLoading(false);
  };

  useEffect(() => {
    load();
  }, []);

  const handleCreate = async () => {
    const kw = keywords
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (kw.length === 0) return;
    try {
      await api.createSubscription({ keywords: kw, frequency: "daily" });
      setShowNew(false);
      setKeywords("");
      load();
    } catch {
      /* ignore */
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await fetch(`/api/subscriptions/${id}`, { method: "DELETE" });
      load();
    } catch {
      /* ignore */
    }
  };

  return (
    <div className="min-h-screen bg-page relative">
      {/* Chrysanthemum decoration */}
      <div className="absolute left-0 top-12 w-32 h-32 opacity-15 pointer-events-none overflow-hidden">
        <img src="/images/chrysanthemum-bloom.svg" alt=""
             className="w-full h-full object-contain" />
      </div>
      <header className="h-12 border-b border-border flex items-center justify-between px-4 md:px-8">
        <div className="flex items-center gap-4">
          <button
            onClick={() => navigate(-1)}
            className="text-text-secondary hover:text-accent text-[13px] font-body"
          >
            ← 返回
          </button>
          <h1 className="font-display text-[16px] text-primary">订阅管理</h1>
        </div>
        <Button variant="primary" size="sm" onClick={() => setShowNew(true)}>
          + 新建订阅
        </Button>
      </header>

      <div className="max-w-[680px] mx-auto px-4 py-8">
        {!loading && subs.length === 0 && (
          <EmptyState
            message="还没有订阅，创建一个来追踪你关心的研究领域"
            action={{ label: "新建订阅", onClick: () => setShowNew(true) }}
          />
        )}

        {subs.map((sub) => (
          <div key={sub.id} className="mb-4 p-4 bg-card border border-border">
            <p className="text-[14px] text-primary font-body">
              关键词:{" "}
              <span className="text-accent">
                {sub.keywords?.join(", ") || "—"}
              </span>
            </p>
            <p className="text-[13px] text-secondary mt-1">
              频率: {sub.frequency === "daily" ? "每日" : "每周"} · 上次:{" "}
              {sub.last_run || "—"} · {sub.enabled ? "✓ 启用" : "已暂停"}
            </p>
            <div className="flex gap-2 mt-3">
              <Button variant="secondary" size="sm">
                编辑
              </Button>
              <Button variant="ghost" size="sm">
                暂停
              </Button>
              <Button variant="ghost" size="sm" onClick={() => handleDelete(sub.id)}>
                删除
              </Button>
            </div>
          </div>
        ))}
      </div>

      <Modal open={showNew} onClose={() => setShowNew(false)} title="新建订阅">
        <div className="space-y-4">
          <div>
            <label className="block text-[13px] text-secondary mb-1">
              关键词 (逗号分隔)
            </label>
            <input
              value={keywords}
              onChange={(e) => setKeywords(e.target.value)}
              placeholder="diffusion model, image generation"
              className="w-full h-10 px-3 text-[14px] bg-input border border-border focus:border-accent focus:outline-none font-body text-primary"
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setShowNew(false)}>
              取消
            </Button>
            <Button variant="primary" onClick={handleCreate}>
              创建
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
