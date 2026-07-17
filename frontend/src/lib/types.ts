export interface PaperRecord {
  uid: string;
  arxiv_id: string;
  title: string;
  authors: Author[];
  abstract: string;
  year: number | null;
  primary_category: string;
  categories: string[];
  doi: string;
  pdf_url: string;
  published: string;
  updated: string;
}

export interface Author {
  name: string;
  affiliation?: string;
}

export interface QualityScore {
  arxiv_id: string;
  quality_score: number;
  reasoning: string;
  novelty: number;
  rigor: number;
  impact: number;
}

export interface PaperWithQuality extends PaperRecord {
  quality_score?: number;
  quality_reasoning?: string;
  quality_novelty?: number;
  quality_rigor?: number;
  quality_impact?: number;
}

export interface SearchResult {
  ranked: PaperWithQuality[];
  total: number;
  iterations: number;
  query: string;
}

export interface SSEEvent {
  type: "stage" | "log" | "result";
  data: Record<string, unknown>;
}

export interface Subscription {
  id: number;
  keywords: string[];
  categories: string[];
  frequency: "daily" | "weekly";
  last_run: string | null;
  enabled: boolean;
}

export interface Recommendation {
  paper: PaperWithQuality;
  reason: string;
  strategy: string;
}

export interface UserStats {
  total_searches: number;
  total_likes: number;
  total_bookmarks: number;
  total_papers_cached: number;
}
