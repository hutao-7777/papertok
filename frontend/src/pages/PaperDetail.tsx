import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import type { PaperWithQuality } from "../lib/types";
import { QualityDetail } from "../components/quality/QualityDetail";
import { Spinner } from "../components/shared/Spinner";
import { Button } from "../components/shared/Button";
import { EmptyState } from "../components/shared/EmptyState";
import { useToast } from "../components/shared/Toast";
import { PaperCard } from "../components/paper/PaperCard";

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function PaperDetail() {
  const { arxivId } = useParams<{ arxivId: string }>();
  const navigate = useNavigate();
  const { showToast } = useToast();
  const [paper, setPaper] = useState<PaperWithQuality | null>(null);
  const [loading, setLoading] = useState(true);
  const [similarPapers, setSimilarPapers] = useState<PaperWithQuality[]>([]);
  const [similarLoading, setSimilarLoading] = useState(true);

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [arxivId]);

  useEffect(() => {
    if (!arxivId) return;
    (async () => {
      setLoading(true);
      try {
        const data = await api.getPaper(arxivId);
        setPaper(data);
      } catch {
        setPaper(null);
      } finally {
        setLoading(false);
      }
    })();
  }, [arxivId]);

  useEffect(() => {
    if (!paper) return;
    // Try to fetch similar papers by category
    (async () => {
      setSimilarLoading(true);
      try {
        const data = await api.getSimilarPapers(paper.arxiv_id);
        setSimilarPapers(data.similar || []);
      } catch {
        // paper detail works fine without similar papers
      } finally {
        setSimilarLoading(false);
      }
    })();
  }, [paper]);

  if (loading) {
    return (
      <div className="min-h-screen bg-page flex items-center justify-center">
        <Spinner size={32} className="text-accent" />
      </div>
    );
  }

  if (!paper) {
    return (
      <div className="min-h-screen bg-page">
        <header className="h-12 border-b border-border flex items-center px-4 md:px-8">
          <button
            onClick={() => navigate(-1)}
            className="text-text-secondary hover:text-accent text-[13px] font-body"
          >
            ← 返回
          </button>
        </header>
        <EmptyState message="arXiv ID 不存在或已撤回" />
      </div>
    );
  }

  const hasQuality = paper.quality_score != null;

  const formatAuthors = () => {
    if (!paper.authors || paper.authors.length === 0) return "";
    return paper.authors
      .map((a) => (typeof a === "string" ? a : a.name || ""))
      .join(", ");
  };

  return (
    <div className="min-h-screen bg-page">
      <header className="sticky top-0 z-40 h-12 bg-page/95 backdrop-blur-sm border-b border-border flex items-center px-4 md:px-8">
        <button
          onClick={() => navigate(-1)}
          className="text-text-secondary hover:text-accent text-[13px] font-body"
        >
          ← 返回
        </button>
      </header>

      <article className="relative max-w-[780px] mx-auto px-4 md:px-8 py-8">
        {/* Plum blossom decoration */}
        <div className="absolute right-0 top-0 w-36 h-36 opacity-20 pointer-events-none overflow-hidden">
          <img src="/images/plum-blossom-branch.svg" alt=""
               className="w-full h-full object-contain" />
        </div>
        <h1 className="font-display text-[32px] font-bold leading-tight text-primary mb-4">
          {paper.title}
        </h1>

        <div className="space-y-1 mb-8">
          {formatAuthors() && (
            <p className="text-[14px] text-secondary font-body">{formatAuthors()}</p>
          )}
          <p className="text-[13px] text-tertiary font-body">
            {paper.categories && paper.categories.length > 0 && (
              <span>{paper.categories.join(" · ")} · </span>
            )}
            {paper.year && <span>{paper.year} · </span>}
            <span
              className="font-mono cursor-pointer hover:text-accent transition-colors"
              onClick={async () => {
                if (!navigator.clipboard) {
                  showToast("当前环境不支持复制", "error");
                  return;
                }
                try {
                  await navigator.clipboard.writeText(paper.arxiv_id);
                  showToast("已复制 arXiv ID", "success");
                } catch {
                  showToast("复制失败", "error");
                }
              }}
              title="点击复制 arXiv ID"
            >
              arxiv:{paper.arxiv_id}
            </span>
            {paper.doi && <span className="font-mono"> · doi:{paper.doi}</span>}
          </p>
          {paper.published && (
            <p className="text-[13px] text-tertiary font-body">Published: {paper.published}</p>
          )}
        </div>

        {paper.abstract && (
          <section className="mb-8">
            <h2 className="font-display text-[16px] text-secondary mb-3">摘要</h2>
            <p className="text-[15px] text-primary/80 font-body leading-relaxed">
              {paper.abstract}
            </p>
          </section>
        )}

        {hasQuality && (
          <section className="mb-8">
            <h2 className="font-display text-[16px] text-secondary mb-3">含金量分析</h2>
            <QualityDetail
              quality_score={paper.quality_score!}
              reasoning={paper.quality_reasoning}
              novelty={paper.quality_novelty}
              rigor={paper.quality_rigor}
              impact={paper.quality_impact}
            />
          </section>
        )}

        <section className="mb-12 mt-8 pt-6 border-t border-border">
          <div className="flex flex-wrap gap-3">
            {paper.pdf_url && paper.pdf_url.startsWith("https://") && (
              <a href={paper.pdf_url} target="_blank" rel="noopener noreferrer">
                <Button variant="primary">📄 查看 PDF</Button>
              </a>
            )}
            <Button variant="secondary" onClick={async () => { try { await api.recordPreference(paper.arxiv_id, "like"); showToast("已记录偏好", "success"); } catch (e) { showToast(e instanceof Error ? e.message : "记录失败", "error"); } }}>
              👍 有用
            </Button>
            <Button variant="secondary" onClick={async () => { try { await api.recordPreference(paper.arxiv_id, "dislike", -0.5); showToast("已记录偏好", "success"); } catch (e) { showToast(e instanceof Error ? e.message : "记录失败", "error"); } }}>
              👎 不相关
            </Button>
            <Button variant="secondary" onClick={async () => { try { await api.recordPreference(paper.arxiv_id, "bookmark"); showToast("已收藏", "success"); } catch (e) { showToast(e instanceof Error ? e.message : "收藏失败", "error"); } }}>
              ☆ 收藏
            </Button>
            <Button variant="ghost" onClick={async () => { try { const blob = await api.exportPapers([paper.arxiv_id], "bibtex"); downloadBlob(blob, `${paper.arxiv_id}.bib`); } catch (e) { showToast(e instanceof Error ? e.message : "导出失败", "error"); } }}>
              💾 导出 BibTeX
            </Button>
          </div>
        </section>

        <section>
          <h2 className="font-display text-[16px] text-secondary mb-3">相似论文推荐</h2>
          {similarLoading ? (
            <Spinner size={20} className="text-tertiary" />
          ) : similarPapers.length > 0 ? (
            <div className="space-y-0">
              {similarPapers.map((p) => (
                <PaperCard key={p.arxiv_id} paper={p} onClick={() => navigate(`/paper/${encodeURIComponent(p.arxiv_id)}`)} showActions={false} />
              ))}
            </div>
          ) : (
            <p className="text-[13px] text-tertiary font-body">
              搜索更多后，这里会显示相关论文
            </p>
          )}
        </section>
      </article>
    </div>
  );
}
