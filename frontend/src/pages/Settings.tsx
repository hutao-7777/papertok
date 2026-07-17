import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { Button } from "../components/shared/Button";
import { Spinner } from "../components/shared/Spinner";

export function Settings() {
  const navigate = useNavigate();
  const [settings, setSettings] = useState<Record<string, string>>({});
  const [apiKey, setApiKey] = useState("");
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const data = await api.getSettings();
        setSettings(data);
      } catch {
        /* ok */
      }
    })();
  }, []);

  const handleSave = async () => {
    try {
      if (apiKey) await api.updateSettings({ llm_api_key: apiKey });
      setTestResult(null);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch {
      /* ignore */
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const key = apiKey || settings.llm_api_key || "";
      const res = await api.testLLM(key);
      setTestResult(`连接成功 · 模型: ${res.model} · 延迟: ${res.elapsed_ms}ms`);
    } catch (e: unknown) {
      setTestResult(`连接失败: ${e instanceof Error ? e.message : "未知错误"}`);
    } finally {
      setTesting(false);
    }
  };

  const handleClearCache = () => { /* TODO */ };
  const handleClearHistory = () => { /* TODO */ };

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
              <label className="block text-[13px] text-secondary font-body mb-1">
                API Key
              </label>
              <div className="flex gap-2">
                <input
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
              <label className="block text-[13px] text-secondary font-body mb-1">模型</label>
              <input
                defaultValue="deepseek-chat"
                className="w-full h-10 px-3 text-[14px] bg-input border-0 border-b border-border focus:border-accent focus:outline-none transition-colors font-body text-primary"
              />
            </div>
          </div>
        </section>

        <section>
          <h2 className="font-display text-[16px] text-primary mb-4">研究领域</h2>
          <div className="grid grid-cols-2 gap-2">
            {[
              "cs.CV 计算机视觉",
              "cs.AI 人工智能",
              "cs.LG 机器学习",
              "cs.CL 计算语言学",
              "cs.IR 信息检索",
              "stat.ML 统计机器学习",
            ].map((f) => (
              <label
                key={f}
                className="flex items-center gap-2 text-[14px] text-secondary font-body cursor-pointer"
              >
                <input
                  type="checkbox"
                  defaultChecked={f.startsWith("cs.CV") || f.startsWith("cs.AI")}
                  className="accent-accent"
                />
                {f}
              </label>
            ))}
          </div>
        </section>

        <section>
          <h2 className="font-display text-[16px] text-primary mb-4">数据管理</h2>
          <div className="flex gap-4">
            <Button variant="secondary" size="sm" onClick={handleClearCache}>
              清空缓存
            </Button>
            <Button variant="secondary" size="sm" onClick={handleClearHistory}>
              清空历史
            </Button>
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
