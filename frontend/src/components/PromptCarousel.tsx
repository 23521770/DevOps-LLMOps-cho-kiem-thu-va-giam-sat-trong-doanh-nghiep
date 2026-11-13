import type React from 'react';
import { useState, useEffect, useRef } from 'react';
import { PROMPT_CATEGORIES, type PromptCategory } from '../data/promptTemplates';
import { ChevronLeft, ChevronRight, ArrowUpRight, Sparkles, CheckCircle2 } from 'lucide-react';

interface PromptCarouselProps {
  onSelectPrompt: (prompt: string) => void;
  defaultCategoryId?: string;
  userBadge?: string;
}

export const PromptCarousel: React.FC<PromptCarouselProps> = ({
  onSelectPrompt,
  defaultCategoryId = 'procurement',
  userBadge,
}) => {
  const [selectedCatId, setSelectedCatId] = useState<string>(defaultCategoryId);
  const scrollContainerRef = useRef<HTMLDivElement>(null);

  // Cập nhật tab mặc định khi người dùng chuyển vai trò
  useEffect(() => {
    if (defaultCategoryId) {
      setSelectedCatId(defaultCategoryId);
    }
  }, [defaultCategoryId]);

  const activeCategory: PromptCategory =
    PROMPT_CATEGORIES.find((c) => c.id === selectedCatId) || PROMPT_CATEGORIES[0];

  const handleScroll = (direction: 'left' | 'right') => {
    if (scrollContainerRef.current) {
      const scrollAmount = direction === 'left' ? -320 : 320;
      scrollContainerRef.current.scrollBy({ left: scrollAmount, behavior: 'smooth' });
    }
  };

  return (
    <div className="w-full max-w-4xl mx-auto space-y-4">
      {/* 1. Thanh phân nhóm danh mục câu hỏi (Category Tabs) */}
      <div className="flex items-center justify-between gap-2 px-1">
        <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar py-1">
          {PROMPT_CATEGORIES.map((cat) => {
            const isActive = cat.id === selectedCatId;
            const isRecommended = cat.id === defaultCategoryId;

            return (
              <button
                type="button"
                key={cat.id}
                onClick={() => setSelectedCatId(cat.id)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap transition-all cursor-pointer relative ${
                  isActive
                    ? 'bg-blue-600 text-white shadow-xs'
                    : 'bg-white hover:bg-slate-100 text-slate-600 border border-slate-200'
                }`}
              >
                <span>{cat.icon}</span>
                <span>{cat.title}</span>
                {isRecommended && (
                  <span
                    className={`text-3xs px-1.5 py-0.2 rounded-full font-medium ${
                      isActive ? 'bg-blue-700 text-white' : 'bg-emerald-100 text-emerald-800'
                    }`}
                    title="Gợi ý phù hợp chuyên môn của vai trò hiện tại"
                  >
                    Phù hợp
                  </span>
                )}
                <span
                  className={`text-3xs px-1.5 py-0.2 rounded-full font-mono ${
                    isActive ? 'bg-blue-800 text-blue-200' : 'bg-slate-100 text-slate-500'
                  }`}
                >
                  {cat.prompts.length}
                </span>
              </button>
            );
          })}
        </div>

        {/* Nút điều hướng Qua trái / Qua phải */}
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => handleScroll('left')}
            className="p-1.5 rounded-full bg-white hover:bg-slate-100 border border-slate-200 text-slate-600 shadow-2xs transition-colors cursor-pointer"
            title="Xem các câu hỏi trước"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => handleScroll('right')}
            className="p-1.5 rounded-full bg-white hover:bg-slate-100 border border-slate-200 text-slate-600 shadow-2xs transition-colors cursor-pointer"
            title="Xem các câu hỏi tiếp theo"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Thông báo gợi ý theo chuyên môn vai trò */}
      <div className="flex items-center gap-1.5 text-2xs text-slate-500 px-1">
        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
        <span>
          Đang hiển thị nhóm <b>{activeCategory.title}</b>
          {activeCategory.id === defaultCategoryId && userBadge ? ` (Chuyên môn trọng tâm của ${userBadge})` : ''}
        </span>
      </div>

      {/* 2. Dải Cards Câu hỏi mẫu cuộn mượt (Smooth Scrolling Carousel) */}
      <div
        ref={scrollContainerRef}
        className="flex gap-3.5 overflow-x-auto pb-2 scroll-smooth snap-x snap-mandatory"
        style={{ scrollbarWidth: 'none', msOverflowStyle: 'none' }}
      >
        {activeCategory.prompts.map((prompt) => (
          <button
            type="button"
            key={prompt}
            onClick={() => onSelectPrompt(prompt)}
            className="min-w-[280px] sm:min-w-[310px] max-w-[320px] p-4 bg-white hover:bg-blue-50/50 border border-slate-200 hover:border-blue-300 rounded-2xl shadow-2xs hover:shadow-sm transition-all cursor-pointer group flex flex-col justify-between shrink-0 snap-start text-left"
          >
            <div>
              <div className="flex items-center gap-1 text-3xs font-semibold uppercase tracking-wider text-blue-600 mb-2">
                <Sparkles className="w-3 h-3 text-amber-500" />
                <span>{activeCategory.title}</span>
              </div>
              <p className="text-xs text-slate-800 group-hover:text-blue-950 font-medium leading-relaxed line-clamp-3">
                "{prompt}"
              </p>
            </div>

            <div className="mt-4 pt-2.5 border-t border-slate-100 flex items-center justify-between text-2xs text-slate-400 group-hover:text-blue-600 font-medium">
              <span>Hỏi câu này</span>
              <ArrowUpRight className="w-3.5 h-3.5 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-transform" />
            </div>
          </button>
        ))}
      </div>
    </div>
  );
};
