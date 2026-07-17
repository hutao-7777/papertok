import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { Button } from "../components/shared/Button";
import { Spinner } from "../components/shared/Spinner";
import { useToast } from "../components/shared/Toast";

export function Settings() {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const [settings, setSettings] = useState<Record<string, string | boolean>>({});
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("deepseek-v4-flash");
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const data = await api.getSettings();
        setSettings(data);
        const m = data.llm_model;
        if (typeof m === "string" && m) setModel(m);
      } catch {
        /* ok */
      }
    })();
  }, []);

  const handleSave = async () => {
    const payload: Record<string, string> = {};
    if (apiKey.trim()) payload.llm_api_key = apiKey.trim();
    if (model.trim()) payload.llm_model = model.trim();
    if (!Object.keys(payload).length) {
      showToast("没有需要保存的更改", "info");
      return;
    }
    try {
      await api.updateSettings(payload);
      setTestResult(null);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
      showToast("设置已保存", "success");
    } catch (e) {
      showToast(e instanceof Error ? e.message : "保存失败", "error");
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      // Empty key lets the backend test with the saved key.
      const res = await api.testLLM(apiKey.trim());
      setTestResult(`连接成功 · 模型: ${res.model} · 延迟: ${res.elapsed_ms}ms`);
    } catch (e: unknown) {
      setTestResult(`连接失败: ${e instanceof Error ? e.message : "未知错误"}`);
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="min-h-screen bg-page relative">
      {/* Orchid decoration */}
      <div className="fixed right-0 bottom-0 w-32 h-32 opacity-15 pointer-events-none z-0">
        <img src="/images/orchid-spray.svg" alt=""
             className="w-full h-full object-contain" />
      </div>
      <header className="h-12 border-b border-border flex items-center px-4 md:px-8">
        <button
          onClick={() => navigate(-1)}
          className="text-text-secondary hover:text-accent text-[13px] font-body"
        >
          ← 返回
        </button>
        <h1 className="ml-4 font-display text-[16px] text-primary">设置</h1>
      </header>

      <div className="max-w-[560px] mx-auto px-4 py-8 space-y-10">
        <section>
          <h2 className="font-display text-[16px] text-primary mb-4">LLM 配置</h2>
          <div className="space-y-4">
            <div>
              <label htmlFor="api-key" className="block text-[13px] text-secondary font-body mb-1">
                API Key
              </label>
              <div className="flex gap-2">
                <input
                  id="api-key"
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={settings.llm_api_key ? "已配置 (输入覆盖)" : "填入 DeepSeek API Key"}
                  className="flex-1 h-10 px-3 text-[14px] bg-input border-0 border-b border-border focus:border-accent focus:outline-none transition-colors font-body text-primary placeholder:text-tertiary"
                />
                <Button variant="secondary" onClick={handleTest} disabled={testing}>
                  {testing ? <Spinner size={16} /> : "测试连接"}
                </Button>
              </div>
              {testResult && (
                <p
                  className={`mt-1 text-[12px] font-body ${
                    testResult.includes("成功") ? "text-quality-high" : "text-accent"
                  }`}
                >
                  {testResult}
                </p>
              )}
            </div>
            <div>
              <label htmlFor="llm-model" className="block text-[13px] text-secondary font-body mb-1">模型</label>
              <input
                id="llm-model"
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder="deepseek-v4-flash"
                className="w-full h-10 px-3 text-[14px] bg-input border-0 border-b border-border focus:border-accent focus:outline-none transition-colors font-body text-primary"
              />
            </div>
          </div>
        </section>

        <section>
          <h2 className="font-display text-[16px] text-primary mb-4">数据管理</h2>
          <div className="p-4 border border-border rounded">
            <p className="text-[13px] text-secondary font-body mb-3">
              偏好记录仅用于首页论文推荐，不会用于其他用途。
            </p>
            <button
              onClick={async () => {
                if (!window.confirm("确定要清空所有偏好记录吗？此操作不可撤销。")) return;
                try {
                  const res = await api.clearPreferences();
                  showToast(`已清空 ${res.deleted} 条偏好记录`, "success");
                } catch (e) {
                  showToast(e instanceof Error ? e.message : "清空失败", "error");
                }
              }}
              className="px-4 py-1.5 border border-accent/50 text-accent font-body text-[13px]
                         hover:bg-accent hover:text-white transition-colors duration-200"
            >
              清空所有偏好记录
            </button>
          </div>
        </section>

        <div className="flex items-center gap-3">
          <Button variant="primary" onClick={handleSave}>
            保存设置
          </Button>
          {saved && (
            <span className="text-[13px] text-quality-high font-body transition-opacity">
              已保存
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
