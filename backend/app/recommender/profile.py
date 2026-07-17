"""User profile building and updating."""

import json
import re
from ..db.sqlite import Database


def simple_tokenize(text: str) -> list[str]:
    """Tokenize text into lowercase words, filtering short/stop words."""
    stop_words = {
        "the", "a", "an", "is", "are", "was", "were", "be", "been",
        "being", "have", "has", "had", "do", "does", "did", "will",
        "would", "could", "should", "may", "might", "can", "shall",
        "to", "of", "in", "for", "on", "with", "at", "by", "from",
        "as", "into", "through", "during", "before", "after", "above",
        "below", "between", "under", "and", "but", "or", "nor", "not",
        "so", "yet", "both", "either", "neither", "each", "every",
        "all", "any", "few", "more", "most", "other", "some", "such",
        "no", "only", "own", "same", "than", "too", "very", "just",
        "that", "this", "these", "those", "it", "its", "we", "they",
        "them", "their", "he", "she", "his", "her", "which", "who",
        "whom", "what", "when", "where", "how", "if", "then", "else",
    }
    words = re.findall(r"[a-zA-Z][a-zA-Z-]*[a-zA-Z]", text.lower())
    return [w for w in words if len(w) > 2 and w not in stop_words]


class ProfileBuilder:
    def __init__(self, db: Database):
        self.db = db

    async def build_profile(self) -> dict:
        """
        Build a user profile from all preference events.

        Computes:
        - top_categories: dict[str, float]  (category -> weighted sum)
        - top_keywords: list[str]  (from paper titles/abstracts of liked papers)
        - quality_threshold: float  (avg quality of liked papers, min 5.0)
        - preferred_years: list[int]
        - total_interactions: int
        """
        events = await self.db.get_preference_events(limit=10000)
        profile = await self.db.get_profile()

        if not events:
            return profile

        # Simple category + keyword aggregation from liked/bookmarked papers
        liked_ids = await self.db.get_liked_papers(limit=200)
        category_counts: dict[str, float] = {}
        all_keywords: dict[str, float] = {}
        all_years: list[int] = []
        quality_sum = 0.0
        quality_count = 0

        papers = await self.db.get_cached_papers(liked_ids)
        for arxiv_id in liked_ids:
            paper = papers.get(arxiv_id)
            if not paper:
                continue

            for cat in paper.get("categories", []):
                category_counts[cat] = category_counts.get(cat, 0.0) + 1.0

            title = paper.get("title", "")
            abstract = paper.get("abstract", "")
            for word in simple_tokenize(title + " " + abstract):
                all_keywords[word] = all_keywords.get(word, 0.0) + 1.0

            year = paper.get("year")
            if year:
                all_years.append(year)

            qs = paper.get("quality_score")
            if qs is not None and qs > 0:
                quality_sum += qs
                quality_count += 1

        # Normalize
        total = sum(category_counts.values()) or 1
        top_categories = {
            k: v / total
            for k, v in sorted(category_counts.items(), key=lambda x: -x[1])[:10]
        }

        top_keywords = [
            k for k, v in sorted(all_keywords.items(), key=lambda x: -x[1])[:20]
        ]

        quality_threshold = (
            max(5.0, quality_sum / quality_count) if quality_count > 0 else 5.0
        )

        # Update profile
        profile["top_categories"] = top_categories
        profile["top_keywords"] = top_keywords
        profile["quality_threshold"] = quality_threshold
        profile["preferred_years"] = sorted(set(all_years), reverse=True)[:5]
        profile["total_interactions"] = len(events)

        await self.db.update_profile(profile)
        return profile
