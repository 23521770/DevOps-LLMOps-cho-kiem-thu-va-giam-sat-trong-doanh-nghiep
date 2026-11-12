import type React from 'react';
import { useState } from 'react';
import type { ChatMessage as ChatMessageType } from '../types/chat';
import { CitationBox } from './CitationBox';
import { ThumbsUp, ThumbsDown, Copy, Check, AlertCircle, CheckCircle2, AlertTriangle, User, Bot } from 'lucide-react';

interface ChatMessageProps {
  message: ChatMessageType;
  userRole?: string;
  onFeedback?: (messageId: string, feedback: 'like' | 'dislike') => void;
}

export const ChatMessage: React.FC<ChatMessageProps> = ({ message, userRole, onFeedback }) => {
  const [copied, setCopied] = useState(false);
  const isUser = message.sender === 'user';
  const meta = message.responseMeta;

  const handleCopy = () => {
    navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const renderInline = (text: string) => {
    const tokens = Array.from(text.matchAll(/\*\*(.*?)\*\*|\[([\w\d\-:]+)\]/g));
    const content: React.ReactNode[] = [];
    let cursor = 0;

    for (const token of tokens) {
      const offset = token.index ?? 0;
      if (offset > cursor) content.push(text.slice(cursor, offset));
      if (token[1]) {
        content.push(<strong key={`bold-${offset}`}>{token[1]}</strong>);
      } else {
        content.push(
          <span key={`chunk-${offset}`} className="px-1.5 py-0.5 mx-0.5 bg-blue-100 text-blue-800 text-xs font-mono rounded font-medium">
            [{token[2]}]
          </span>,
        );
      }
      cursor = offset + token[0].length;
    }
    if (cursor < text.length) content.push(text.slice(cursor));
    return content;
  };

  // Render một tập Markdown nhỏ bằng React node, không chèn HTML từ RAG.
  const renderFormattedText = (text: string) => {
    const lines = Array.from(text.matchAll(/[^\n]*(?:\n|$)/g)).filter((match) => match[0]);
    return lines.map((match) => {
      const line = match[0].replace(/\n$/, '');
      const key = `line-${match.index}`;

      if (line.trim().startsWith('- ') || line.trim().startsWith('* ')) {
        return (
          <li key={key} className="ml-4 list-disc">
            {renderInline(line.replace(/^\s*[-*]\s+/, ''))}
          </li>
        );
      }

      if (!line.trim()) {
        return <div key={key} className="h-2" />;
      }

      return (
        <p key={key} className="mb-1 leading-relaxed">
          {renderInline(line)}
        </p>
      );
    });
  };

  return (
    <div className={`py-4 px-4 sm:px-6 flex gap-4 ${isUser ? 'bg-white' : 'bg-slate-50/70 border-y border-slate-100'}`}>
      {/* Avatar */}
      <div className="shrink-0">
        {isUser ? (
          <div className="w-8 h-8 rounded-full bg-blue-600 text-white flex items-center justify-center font-bold text-sm shadow-xs">
            <User className="w-4 h-4" />
          </div>
        ) : (
          <div className="w-8 h-8 rounded-full bg-linear-to-tr from-indigo-600 to-blue-500 text-white flex items-center justify-center font-bold text-sm shadow-xs">
            <Bot className="w-4 h-4" />
          </div>
        )}
      </div>

      {/* Main Content Area */}
      <div className="flex-1 min-w-0">
        {/* Header: Sender name, department, timestamp */}
        <div className="flex items-center justify-between gap-2 mb-1.5">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-sm text-slate-900">
              {isUser ? message.userFullName : 'Trợ lý Pháp chế & Quy chế Mua sắm'}
            </span>
            <span className="text-xs text-slate-400">
              {isUser ? `(${message.department})` : '• RAG AI Assistant'}
            </span>
          </div>

          <span className="text-2xs text-slate-400 font-mono">
            {message.timestamp}
          </span>
        </div>

        {/* Status Badge (Chỉ hiện cho Assistant) */}
        {!isUser && meta && (
          <div className="mb-2">
            {meta.status === 'ANSWERED' && (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-50 text-emerald-700 border border-emerald-200">
                <CheckCircle2 className="w-3.5 h-3.5" />
                Đủ căn cứ quy định
              </span>
            )}
            {meta.status === 'INSUFFICIENT_EVIDENCE' && (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-50 text-amber-700 border border-amber-200">
                <AlertTriangle className="w-3.5 h-3.5" />
                Chưa có văn bản quy định cụ thể trong kho tri thức
              </span>
            )}
            {meta.status === 'ERROR' && (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-rose-50 text-rose-700 border border-rose-200">
                <AlertCircle className="w-3.5 h-3.5" />
                Lỗi truy vấn: {meta.error?.message || 'Không thể xử lý'}
              </span>
            )}
          </div>
        )}

        {/* Text Content */}
        <div className="text-sm text-slate-800 break-words">
          {renderFormattedText(message.content)}
        </div>

        {/* Citations Box (Accordion) */}
        {!isUser && meta && (
          <CitationBox
            citations={meta.citations || []}
            sources={meta.sources || []}
            retrievedContexts={meta.retrieved_contexts || []}
            userRole={userRole}
          />
        )}

        {/* Action bar (Copy, Feedback Like/Dislike) */}
        {!isUser && (
          <div className="mt-3 flex items-center justify-between text-xs text-slate-500 pt-1 select-none">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex items-center gap-1 px-2 py-1 rounded hover:bg-slate-200/70 text-slate-600 transition-colors"
                title="Sao chép câu trả lời"
              >
                {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copied ? 'Đã sao chép' : 'Sao chép'}</span>
              </button>

              {onFeedback && (
                <div className="flex items-center gap-1 border-l border-slate-300 pl-2">
                  <span className="text-2xs text-slate-400 mr-1">Đánh giá câu trả lời:</span>
                  <button
                    type="button"
                    onClick={() => onFeedback(message.id, 'like')}
                    className={`p-1 rounded hover:bg-slate-200/70 transition-colors ${
                      message.feedback === 'like' ? 'text-emerald-600 bg-emerald-50' : 'text-slate-400 hover:text-slate-600'
                    }`}
                    title="Câu trả lời hữu ích, đúng căn cứ"
                  >
                    <ThumbsUp className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onFeedback(message.id, 'dislike')}
                    className={`p-1 rounded hover:bg-slate-200/70 transition-colors ${
                      message.feedback === 'dislike' ? 'text-rose-600 bg-rose-50' : 'text-slate-400 hover:text-slate-600'
                    }`}
                    title="Câu trả lời chưa đúng hoặc thiếu căn cứ"
                  >
                    <ThumbsDown className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}
            </div>

            {/* Hiển thị latency nhỏ góc phải cho mọi người dùng */}
            {meta?.latency_ms && (
              <span className="text-2xs text-slate-400 font-mono">
                ⚡ {(meta.latency_ms / 1000).toFixed(2)}s
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
