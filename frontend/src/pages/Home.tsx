import { HeroSearch } from "../components/search/HeroSearch";
import { RecommendFeed } from "../components/recommend/RecommendFeed";

export function Home() {
  return (
    <div>
      <HeroSearch />
      <div className="max-w-[900px] mx-auto px-4 md:px-8 pb-20">
        <h2 className="font-display text-[16px] text-text-tertiary mb-6 mt-12">今日推荐</h2>
        <RecommendFeed />
      </div>
    </div>
  );
}
