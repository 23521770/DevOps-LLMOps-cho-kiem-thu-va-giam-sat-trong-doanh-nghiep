import type React from 'react';
import type { ChatSession } from '../types/chat';
import { Plus, MessageSquare, Trash2, Sparkles, Building2 } from 'lucide-react';

interface SidebarProps {
  sessions: ChatSession[];
  activeSessionId: string | null;
  onSelectSession: (sessionId: string) => void;
  onNewChat: () => void;
  onDeleteSession: (sessionId: string) => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  sessions,
  activeSessionId,
  onSelectSession,
  onNewChat,
  onDeleteSession,
}) => {
  const handleDelete = (e: React.MouseEvent, sessionId: string) => {
    e.stopPropagation();
    if (window.confirm('Bạn có chắc chắn muốn xóa cuộc trò chuyện này không?')) {
      onDeleteSession(sessionId);
    }
  };

  return (
    <aside className="w-72 bg-[#1e1f20] text-slate-200 flex flex-col h-full border-r border-[#2d2e30] shrink-0 select-none">
      {/* 1. Brand Header: Khôi phục tên doanh nghiệp ở góc trên cùng bên trái */}
      <div className="p-4 border-b border-[#2d2e30] flex items-center gap-3">
        <div className="w-9 h-9 rounded-xl bg-blue-600 flex items-center justify-center text-white shadow-md shadow-blue-500/20 shrink-0">
          <Building2 className="w-5 h-5" />
        </div>
        <div className="min-w-0">
          <h1 className="font-bold text-sm text-white tracking-tight truncate">
            RAG Enterprise
          </h1>
          <p className="text-2xs text-slate-400 truncate">
            Trợ lý Quy chế Doanh nghiệp
          </p>
        </div>
      </div>

      {/* 2. Nút Cuộc trò chuyện mới ngay bên dưới */}
      <div className="p-3.5">
        <button
          type="button"
          onClick={onNewChat}
          className="w-full flex items-center gap-3 px-4 py-3 rounded-full bg-[#282a2c] hover:bg-[#333538] text-sm font-medium text-slate-100 shadow-sm border border-[#37393b] hover:border-[#484a4d] transition-all cursor-pointer group"
        >
          <Plus className="w-5 h-5 text-blue-400 group-hover:rotate-90 transition-transform duration-200" />
          <span>Cuộc trò chuyện mới</span>
        </button>
      </div>

      {/* 3. Danh sách Lịch sử trò chuyện */}
      <div className="flex-1 overflow-y-auto px-2 py-1 space-y-1">
        <div className="px-3 py-2 text-2xs font-semibold text-slate-400 uppercase tracking-wider flex items-center justify-between">
          <span>Gần đây</span>
          <span className="text-3xs font-mono text-slate-500">{sessions.length} phiên</span>
        </div>

        {sessions.length === 0 ? (
          <div className="px-4 py-8 text-center text-xs text-slate-500">
            <Sparkles className="w-6 h-6 mx-auto mb-2 text-slate-600" />
            <span>Chưa có lịch sử. Nhập câu hỏi để bắt đầu phiên mới!</span>
          </div>
        ) : (
          sessions.map((sess) => {
            const isActive = sess.id === activeSessionId;
            return (
              <div
                key={sess.id}
                className={`group flex items-center justify-between px-3 py-2.5 rounded-xl text-xs font-medium cursor-pointer transition-all ${
                  isActive
                    ? 'bg-[#2b2d30] text-white shadow-2xs'
                    : 'text-slate-300 hover:bg-[#282a2c] hover:text-white'
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectSession(sess.id)}
                  className="flex items-center gap-2.5 truncate flex-1 mr-2 text-left"
                >
                  <MessageSquare className={`w-4 h-4 shrink-0 ${isActive ? 'text-blue-400' : 'text-slate-500'}`} />
                  <span className="truncate">{sess.title}</span>
                </button>

                {/* Nút xóa session (hỏi xác nhận trước khi xóa) */}
                <button
                  type="button"
                  onClick={(e) => handleDelete(e, sess.id)}
                  className="opacity-0 group-hover:opacity-100 p-1 hover:text-rose-400 hover:bg-slate-700/60 rounded transition-all shrink-0"
                  title="Xóa cuộc trò chuyện này"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            );
          })
        )}
      </div>

      {/* Chân trang Sidebar tối giản, bỏ phần thẻ user dư thừa */}
      <div className="p-3 border-t border-[#2d2e30] text-center text-3xs text-slate-500">
        RAG LLMOps • Doanh nghiệp v1.0
      </div>
    </aside>
  );
};
