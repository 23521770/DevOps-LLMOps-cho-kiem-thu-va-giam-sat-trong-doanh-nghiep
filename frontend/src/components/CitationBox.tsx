import type React from 'react';
import { useState } from 'react';
import type { Citation, SourceItem, RetrievedContext } from '../types/chat';
import { BookOpen, ChevronDown, ChevronUp, Copy, Check, FileText, Eye, X } from 'lucide-react';

interface CitationBoxProps {
  citations: Citation[];
  sources: SourceItem[];
  retrievedContexts?: RetrievedContext[];
  userRole?: string;
}

export const CitationBox: React.FC<CitationBoxProps> = ({
  citations,
  sources,
  retrievedContexts = [],
  userRole,
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [selectedRawText, setSelectedRawText] = useState<{
    title: string;
    docNumber?: string;
    article?: string;
    chunkId: string;
    text: string;
  } | null>(null);

  if ((!citations || citations.length === 0) && (!sources || sources.length === 0)) {
    return null;
  }

  // Tìm nguyên văn bản gốc từ retrievedContexts dựa theo chunk_id
  const getRawTextForChunk = (chunkId: string): string => {
    const found = retrievedContexts.find(
      (rc) => rc.payload?.chunk_id === chunkId
    );
    if (found?.payload?.text || found?.payload?.text_raw) {
      return found.payload.text || found.payload.text_raw || '';
    }
    return 'Không có nội dung văn bản gốc trong payload.';
  };

  const handleCopyCitation = () => {
    const textList = citations.map((c, i) => {
      const parts = [
        c.title,
        c.document_number ? `Số: ${c.document_number}` : '',
        c.article_number ? `${c.article_number}` : '',
        c.clause_number ? `Khoản ${c.clause_number}` : '',
      ].filter(Boolean);
      return `[${i + 1}] ${parts.join(', ')} (ID: ${c.chunk_id})`;
    });

    const fullText = `CĂN CỨ PHÁP LÝ THẨM ĐỊNH:\n${textList.join('\n')}`;
    navigator.clipboard.writeText(fullText);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const isLegalOrAdmin = userRole === 'legal' || userRole === 'admin';

  return (
    <>
      <div className="mt-3 border border-blue-200 bg-blue-50/50 rounded-xl overflow-hidden text-sm transition-all">
        <div className="px-4 py-2.5 flex items-center justify-between hover:bg-blue-100/60 select-none">
          <button
            type="button"
            onClick={() => setIsOpen(!isOpen)}
            aria-expanded={isOpen}
            className="flex flex-1 items-center gap-2 text-left text-blue-900 font-medium"
          >
            <BookOpen className="w-4 h-4 text-blue-600" />
            <span>Căn cứ trích dẫn văn bản ({citations.length} nguồn trực tiếp)</span>
          </button>
          <div className="flex items-center gap-2">
            {isLegalOrAdmin && citations.length > 0 && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  handleCopyCitation();
                }}
                className="inline-flex items-center gap-1 text-xs px-2.5 py-1 bg-white hover:bg-blue-50 text-blue-700 border border-blue-300 rounded-md shadow-2xs font-medium transition-colors"
                title="Sao chép trích dẫn chuẩn pháp lý"
              >
                {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                {copied ? 'Đã chép' : 'Sao chép căn cứ'}
              </button>
            )}
            {isOpen ? <ChevronUp className="w-4 h-4 text-blue-600" /> : <ChevronDown className="w-4 h-4 text-blue-600" />}
          </div>
        </div>

        {isOpen && (
          <div className="px-4 py-3 border-t border-blue-200 bg-white/70 space-y-3">
            {/* Nguồn trích dẫn chính thức */}
            {citations.length > 0 && (
              <div>
                <div className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">
                  Trích dẫn trực tiếp trong câu trả lời:
                </div>
                <div className="space-y-2">
                  {citations.map((c) => {
                    const rawText = getRawTextForChunk(c.chunk_id);
                    return (
                      <div key={c.chunk_id} className="p-3 bg-white border border-slate-200 rounded-xl shadow-2xs hover:border-blue-300 transition-colors">
                        <div className="flex items-start justify-between gap-2">
                          <div className="font-medium text-slate-900 flex items-center gap-1.5">
                            <FileText className="w-4 h-4 text-blue-600 shrink-0" />
                            <span>{c.title}</span>
                          </div>
                          <span className="shrink-0 text-xs px-2 py-0.5 bg-blue-100 text-blue-800 font-mono rounded">
                            [{c.chunk_id.split(':')[0]}]
                          </span>
                        </div>

                        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                          <div className="flex flex-wrap gap-2 items-center">
                            {c.document_number && (
                              <span className="bg-slate-100 px-2 py-0.5 rounded">Số hiệu: <b>{c.document_number}</b></span>
                            )}
                            {c.article_number && (
                              <span className="bg-emerald-50 text-emerald-700 px-2 py-0.5 rounded border border-emerald-200">
                                <b>{c.article_number}</b>
                              </span>
                            )}
                            {c.clause_number && (
                              <span className="bg-slate-100 px-2 py-0.5 rounded">Khoản: <b>{c.clause_number}</b></span>
                            )}
                          </div>

                          {/* Nút xem nguyên văn văn bản gốc */}
                          <button
                            type="button"
                            onClick={() =>
                              setSelectedRawText({
                                title: c.title,
                                docNumber: c.document_number,
                                article: c.article_number,
                                chunkId: c.chunk_id,
                                text: rawText,
                              })
                            }
                            className="inline-flex items-center gap-1 text-xs px-2.5 py-1 bg-blue-600 hover:bg-blue-700 text-white rounded-md font-medium shadow-2xs transition-colors cursor-pointer"
                          >
                            <Eye className="w-3.5 h-3.5" />
                            <span>Xem nguyên văn bản gốc</span>
                          </button>
                        </div>

                        {isLegalOrAdmin && (
                          <div className="mt-2 text-2xs text-slate-400 font-mono truncate" title={c.chunk_id}>
                            Chunk ID: {c.chunk_id}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Tất cả nguồn liên quan trong retrieval (Chỉ chuyên viên Pháp chế hoặc Kỹ sư LLMOps xem sâu) */}
            {isLegalOrAdmin && sources.length > citations.length && (
              <div className="pt-2 border-t border-slate-200">
                <div className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5 flex items-center justify-between">
                  <span>Các đoạn văn bản liên quan khác trong kho tri thức ({sources.length}):</span>
                  <span className="text-3xs text-blue-600 font-normal">Đặc quyền chuyên viên Pháp chế</span>
                </div>
                <div className="space-y-1.5">
                  {sources.slice(0, 5).map((s) => {
                    const rawText = getRawTextForChunk(s.chunk_id);
                    return (
                      <div key={s.chunk_id} className="flex items-center justify-between gap-2 text-xs p-2 bg-slate-50 hover:bg-slate-100 rounded-lg border border-slate-200/60 transition-colors">
                        <div className="truncate flex-1">
                          <span className="font-medium text-slate-700">{s.title}</span>
                          {s.article_number && <span className="text-emerald-700 font-medium ml-1">({s.article_number})</span>}
                          {s.score && <span className="text-slate-400 ml-1">score: {s.score.toFixed(3)}</span>}
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            setSelectedRawText({
                              title: s.title,
                              docNumber: s.document_number,
                              article: s.article_number,
                              chunkId: s.chunk_id,
                              text: rawText,
                            })
                          }
                          className="shrink-0 text-2xs text-blue-600 hover:text-blue-800 font-medium flex items-center gap-0.5"
                        >
                          <Eye className="w-3 h-3" />
                          <span>Chi tiết</span>
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* MODAL XEM NGUYÊN VĂN BẢN GỐC (RAW TEXT) */}
      {selectedRawText && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Nguyên văn nguồn trích dẫn"
          className="fixed inset-0 bg-slate-900/60 backdrop-blur-2xs z-50 flex items-center justify-center p-4 animate-in fade-in duration-150"
        >
          <div className="bg-white rounded-2xl shadow-2xl max-w-2xl w-full max-h-[80vh] flex flex-col border border-slate-200 overflow-hidden">
            {/* Header Modal */}
            <div className="p-4 border-b border-slate-200 flex items-start justify-between gap-3 bg-slate-50">
              <div className="flex items-start gap-2.5">
                <div className="p-2 bg-blue-100 text-blue-700 rounded-lg shrink-0 mt-0.5">
                  <BookOpen className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-bold text-sm text-slate-900 leading-snug">
                    {selectedRawText.title}
                  </h3>
                  <div className="flex flex-wrap gap-2 text-xs text-slate-500 mt-1">
                    {selectedRawText.docNumber && (
                      <span className="bg-white border border-slate-200 px-2 py-0.5 rounded">
                        Số: <b>{selectedRawText.docNumber}</b>
                      </span>
                    )}
                    {selectedRawText.article && (
                      <span className="bg-emerald-50 text-emerald-700 border border-emerald-200 px-2 py-0.5 rounded font-medium">
                        {selectedRawText.article}
                      </span>
                    )}
                  </div>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setSelectedRawText(null)}
                aria-label="Đóng cửa sổ nguyên văn"
                className="p-1.5 text-slate-400 hover:text-slate-600 hover:bg-slate-200 rounded-lg transition-colors shrink-0"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Nội dung nguyên văn (Raw Text) */}
            <div className="p-5 overflow-y-auto flex-1 bg-white">
              <div className="text-2xs font-semibold text-slate-400 uppercase tracking-wider mb-2">
                Trích lục nguyên văn từ cơ sở dữ liệu tri thức (Qdrant Chunk):
              </div>
              <div className="p-4 bg-slate-50 border border-slate-200 rounded-xl text-slate-800 text-sm leading-relaxed whitespace-pre-wrap font-sans select-text">
                {selectedRawText.text}
              </div>

              <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-2xs text-slate-400">
                <span className="font-mono truncate max-w-sm">Chunk ID: {selectedRawText.chunkId}</span>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard.writeText(selectedRawText.text);
                    setCopied(true);
                    setTimeout(() => setCopied(false), 2000);
                  }}
                  className="inline-flex items-center gap-1 text-xs px-2.5 py-1 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-md font-medium transition-colors"
                >
                  {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copied ? 'Đã sao chép' : 'Sao chép đoạn trích'}</span>
                </button>
              </div>
            </div>

            {/* Footer Modal */}
            <div className="p-3 border-t border-slate-200 bg-slate-50 flex justify-end">
              <button
                type="button"
                onClick={() => setSelectedRawText(null)}
                className="px-4 py-2 bg-slate-800 hover:bg-slate-900 text-white text-xs font-semibold rounded-lg transition-colors"
              >
                Đóng
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
