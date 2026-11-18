import type React from 'react';
import { useCallback, useState, useEffect, useRef } from 'react';
import { useAuth } from '../context/AuthContext';
import { Sidebar } from '../components/Sidebar';
import { ChatMessage } from '../components/ChatMessage';
import { TelemetryBar } from '../components/TelemetryBar';
import { UserMenu } from '../components/UserMenu';
import { PromptCarousel } from '../components/PromptCarousel';
import type { ChatSession, ChatMessage as ChatMessageType, AskResponse, RuntimeVersion } from '../types/chat';
import { askQuestion, getRuntimeVersion, checkReadyHealth } from '../services/ragApi';
import { Send, Loader2, Sparkles, AlertCircle, RefreshCw, Menu, X } from 'lucide-react';

export const ChatPage: React.FC = () => {
  const { currentUser } = useAuth();
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  // activeSessionId = null nghĩa là đang ở trạng thái chuẩn bị bắt đầu cuộc trò chuyện mới (chưa lưu)
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [inputQuestion, setInputQuestion] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [lastMeta, setLastMeta] = useState<AskResponse | undefined>(undefined);
  const [runtimeVersion, setRuntimeVersion] = useState<RuntimeVersion | null>(null);
  const [isReady, setIsReady] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [queryError, setQueryError] = useState<string | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const SESSIONS_STORAGE_KEY = currentUser ? `gemini_rag_sessions_${currentUser.id}` : null;

  // 1. Tải danh sách các phiên chat thực sự đã có tin nhắn
  useEffect(() => {
    if (!SESSIONS_STORAGE_KEY) return;
    const saved = localStorage.getItem(SESSIONS_STORAGE_KEY);
    if (saved) {
      try {
        const parsed: ChatSession[] = JSON.parse(saved);
        // Lọc bỏ những phiên rỗng (chưa có tin nhắn)
        const validSessions = parsed.filter((s) => s.messages && s.messages.length > 0);
        setSessions(validSessions);
        if (validSessions.length > 0) {
          setActiveSessionId(validSessions[0].id);
        } else {
          setActiveSessionId(null);
        }
      } catch {
        setSessions([]);
        setActiveSessionId(null);
      }
    } else {
      setSessions([]);
      setActiveSessionId(null);
    }
  }, [SESSIONS_STORAGE_KEY]);

  // 2. Lưu sessions vào localStorage (chỉ lưu các session có tin nhắn)
  useEffect(() => {
    if (SESSIONS_STORAGE_KEY) {
      const validSessions = sessions.filter((s) => s.messages && s.messages.length > 0);
      localStorage.setItem(SESSIONS_STORAGE_KEY, JSON.stringify(validSessions));
    }
  }, [sessions, SESSIONS_STORAGE_KEY]);

  // Lấy danh sách tin nhắn của phiên đang mở (nếu activeSessionId = null thì danh sách rỗng)
  const activeSession = sessions.find((s) => s.id === activeSessionId);
  const messages = activeSession?.messages || [];
  const scrollSignal = `${activeSessionId ?? 'new'}:${messages.length}:${isLoading}`;

  // Tự động cuộn xuống cuối khi có tin nhắn mới
  useEffect(() => {
    if (!scrollSignal) return;
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [scrollSignal]);

  // Kiểm tra sức khỏe của container backend RAG
  const checkHealth = useCallback(async () => {
    const ready = await checkReadyHealth();
    setIsReady(ready);
    if (ready) {
      const ver = await getRuntimeVersion();
      setRuntimeVersion(ver);
    }
  }, []);

  useEffect(() => {
    checkHealth();
    const interval = setInterval(checkHealth, 15000);
    return () => clearInterval(interval);
  }, [checkHealth]);

  // Bấm "+ Cuộc trò chuyện mới": Chỉ reset màn hình về trạng thái mới, KHÔNG tự ý lưu vào lịch sử!
  const handleNewChat = () => {
    setActiveSessionId(null);
    setInputQuestion('');
    setLastMeta(undefined);
    setQueryError(null);
    setTimeout(() => inputRef.current?.focus(), 100);
  };

  // Xóa một phiên trò chuyện (đã hỏi xác nhận ở Sidebar)
  const handleDeleteSession = (sessionId: string) => {
    setSessions((prev) => {
      const filtered = prev.filter((s) => s.id !== sessionId);
      if (sessionId === activeSessionId) {
        if (filtered.length > 0) {
          setActiveSessionId(filtered[0].id);
        } else {
          setActiveSessionId(null);
        }
      }
      return filtered;
    });
  };

  // Gửi câu hỏi (CHỈ KHI NGƯỜI DÙNG BẤM GỬI/ENTER MỚI BẮT ĐẦU TẠO PHIÊN CHAT)
  const handleSend = async (questionToSend?: string) => {
    const q = (questionToSend || inputQuestion).trim();
    if (!q || isLoading || !currentUser) return;

    setQueryError(null);
    setInputQuestion('');

    const now = new Date().toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });

    const userMsg: ChatMessageType = {
      id: `user-${Date.now()}`,
      sender: 'user',
      content: q,
      timestamp: now,
      userId: currentUser.id,
      userFullName: currentUser.fullName,
      department: currentUser.department,
    };

    let targetSessionId = activeSessionId;

    // Nếu đang ở trạng thái mới (chưa có session ID), tạo phiên mới ngay tại đây
    if (!targetSessionId) {
      targetSessionId = `session-${Date.now()}`;
      const title = q.length > 32 ? `${q.substring(0, 32)}...` : q;
      const newSession: ChatSession = {
        id: targetSessionId,
        title: title,
        createdAt: new Date().toISOString(),
        userId: currentUser.id,
        messages: [userMsg],
      };
      setSessions((prev) => [newSession, ...prev]);
      setActiveSessionId(targetSessionId);
    } else {
      // Đã có phiên, thêm tin nhắn vào phiên hiện tại
      setSessions((prev) =>
        prev.map((s) => {
          if (s.id === targetSessionId) {
            return {
              ...s,
              messages: [...s.messages, userMsg],
            };
          }
          return s;
        })
      );
    }

    setIsLoading(true);

    try {
      // Gọi sang RAG API
      const result = await askQuestion(q);
      setLastMeta(result);

      const botMsg: ChatMessageType = {
        id: `bot-${Date.now()}`,
        sender: 'assistant',
        content:
          result.answer ||
          (result.status === 'INSUFFICIENT_EVIDENCE'
            ? 'Không tìm thấy đủ căn cứ pháp lý trong kho tri thức để trả lời câu hỏi này.'
            : 'Hệ thống không thể phản hồi câu trả lời hợp lệ.'),
        timestamp: new Date().toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' }),
        userId: 'rag-engine',
        userFullName: 'Trợ lý AI Doanh nghiệp',
        department: 'RAG Runtime',
        responseMeta: result,
      };

      setSessions((prev) =>
        prev.map((s) => {
          if (s.id === targetSessionId) {
            return {
              ...s,
              messages: [...s.messages, botMsg],
            };
          }
          return s;
        })
      );
    } catch (err: unknown) {
      const errorMsg = err instanceof Error ? err.message : 'Lỗi kết nối tới RAG Service';
      setQueryError(errorMsg);

      const errorBotMsg: ChatMessageType = {
        id: `bot-err-${Date.now()}`,
        sender: 'assistant',
        content: `⚠️ **Không thể hoàn tất truy vấn:** ${errorMsg}`,
        timestamp: new Date().toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' }),
        userId: 'rag-engine',
        userFullName: 'Trợ lý AI',
        department: 'Hệ thống',
      };

      setSessions((prev) =>
        prev.map((s) => {
          if (s.id === targetSessionId) {
            return {
              ...s,
              messages: [...s.messages, errorBotMsg],
            };
          }
          return s;
        })
      );
    } finally {
      setIsLoading(false);
      setTimeout(() => inputRef.current?.focus(), 100);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleFeedback = (messageId: string, feedback: 'like' | 'dislike') => {
    setSessions((prev) =>
      prev.map((s) => {
        if (s.id === activeSessionId) {
          return {
            ...s,
            messages: s.messages.map((m) =>
              m.id === messageId ? { ...m, feedback: m.feedback === feedback ? null : feedback } : m
            ),
          };
        }
        return s;
      })
    );
  };

  return (
    <div className="flex h-screen bg-white overflow-hidden font-sans">
      {/* Mobile Drawer Overlay */}
      {sidebarOpen && (
        <button
          type="button"
          aria-label="Đóng menu"
          className="fixed inset-0 bg-slate-900/60 z-40 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Sidebar Lịch sử trò chuyện */}
      <div
        className={`fixed lg:static inset-y-0 left-0 z-50 transform ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        } lg:translate-x-0 transition-transform duration-200 ease-in-out`}
      >
        <Sidebar
          sessions={sessions}
          activeSessionId={activeSessionId}
          onSelectSession={(id) => {
            setActiveSessionId(id);
            setSidebarOpen(false);
          }}
          onNewChat={() => {
            handleNewChat();
            setSidebarOpen(false);
          }}
          onDeleteSession={handleDeleteSession}
        />
      </div>

      {/* Main Workspace */}
      <div className="flex-1 flex flex-col h-full min-w-0 bg-[#f8fafc]">
        {/* Header Bar tối giản */}
        <header className="h-16 bg-white border-b border-slate-200/80 px-4 sm:px-6 flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(!sidebarOpen)}
              className="lg:hidden p-2 rounded-xl text-slate-600 hover:bg-slate-100 transition-colors"
              title="Menu"
            >
              {sidebarOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>

            <div className="flex items-center gap-2">
              <span className="text-xl">✨</span>
              <div>
                <h2 className="font-bold text-sm text-slate-900 flex items-center gap-2">
                  <span>Trợ lý Quy chế Doanh nghiệp</span>
                  <span className="text-3xs font-mono px-2 py-0.5 bg-blue-50 text-blue-700 rounded-full border border-blue-200 font-semibold">
                    RAG LLMOps
                  </span>
                </h2>
                <p className="text-2xs text-slate-500 hidden sm:block">
                  Tra cứu dựa trên kho tri thức văn bản pháp luật và quy chế doanh nghiệp
                </p>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {/* User Menu ở góc trên bên phải tích hợp chuyển vai trò và đăng xuất */}
            <UserMenu />
          </div>
        </header>

        {/* Thanh thông tin quyền hạn và góc nhìn nghiệp vụ theo vai trò */}
        {currentUser?.privileges?.roleHighlight && (
          <div className="bg-blue-50/80 border-b border-blue-100 px-4 py-1.5 flex items-center justify-between text-2xs text-blue-900 shrink-0">
            <div className="flex items-center gap-1.5 truncate">
              <span className="font-bold">{currentUser.badge}:</span>
              <span className="text-blue-700 truncate">{currentUser.privileges.roleHighlight}</span>
            </div>
            <span className="text-3xs font-mono bg-blue-100/70 text-blue-800 px-2 py-0.5 rounded shrink-0">
              {currentUser.role.toUpperCase()}
            </span>
          </div>
        )}

        {/* Nội dung Chat hoặc Màn hình chào mừng Gemini */}
        <div className="flex-1 overflow-y-auto">
          {messages.length === 0 ? (
            /* MÀN HÌNH CHÀO MỪNG CHUẨN GEMINI CÓ CAROUSEL CÂU HỎI MẪU */
            <div className="max-w-4xl mx-auto px-4 py-8 md:py-14 flex flex-col items-center justify-center text-center animate-in fade-in duration-300">
              <div className="w-14 h-14 rounded-2xl bg-linear-to-tr from-blue-600 via-indigo-500 to-amber-400 text-white flex items-center justify-center text-2xl shadow-xl shadow-blue-500/20 mb-4">
                ✨
              </div>

              <div className="text-xs font-semibold text-blue-600 mb-1 flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-blue-600" />
                <span>Xin chào {currentUser?.fullName} ({currentUser?.department})</span>
              </div>

              <h1 className="text-2xl sm:text-3xl font-bold text-slate-900 tracking-tight mb-2">
                Chúng ta nên bắt đầu từ đâu nhỉ?
              </h1>

              <p className="text-xs text-slate-500 max-w-lg mb-8">
                Tra cứu các quy định về lựa chọn nhà thầu, bảo đảm dự thầu, chào hàng cạnh tranh hoặc lướt chọn câu hỏi mẫu bên dưới:
              </p>

              {/* CAROUSEL CÂU HỎI MẪU THEO PHÂN NHÓM CÓ NÚT TRÁI/PHẢI */}
              <PromptCarousel
                onSelectPrompt={(prompt) => handleSend(prompt)}
                defaultCategoryId={currentUser?.privileges?.defaultCategoryId}
                userBadge={currentUser?.badge}
              />
            </div>
          ) : (
            /* DANH SÁCH TIN NHẮN ĐANG TRÒ CHUYỆN */
            <div className="max-w-4xl mx-auto divide-y divide-slate-100">
              {messages.map((msg) => (
                <ChatMessage
                  key={msg.id}
                  message={msg}
                  userRole={currentUser?.role}
                  onFeedback={handleFeedback}
                />
              ))}

              {/* Loading Indicator */}
              {isLoading && (
                <div className="py-6 px-4 sm:px-6 flex gap-4 bg-white/70 animate-pulse">
                  <div className="w-8 h-8 rounded-full bg-linear-to-tr from-indigo-600 to-blue-500 text-white flex items-center justify-center font-bold text-sm shadow-xs shrink-0">
                    ✨
                  </div>
                  <div className="flex-1">
                    <div className="flex items-center gap-2 mb-2">
                      <span className="font-semibold text-sm text-slate-900">Trợ lý AI Doanh nghiệp</span>
                      <span className="text-xs text-slate-400">• Đang tra cứu văn bản...</span>
                    </div>
                    <div className="flex items-center gap-2 text-xs text-blue-600 font-medium">
                      <Loader2 className="w-4 h-4 animate-spin" />
                      <span>Đang tìm kiếm căn cứ pháp lý trong Qdrant và gọi AWS Bedrock Claude...</span>
                    </div>
                  </div>
                </div>
              )}

              <div ref={messagesEndRef} />
            </div>
          )}
        </div>

        {/* Khung nhập liệu (Prompt Input Box) */}
        <div className="p-4 bg-white/90 backdrop-blur-xs border-t border-slate-200">
          {queryError && (
            <div className="max-w-3xl mx-auto mb-2.5 p-2.5 bg-rose-50 border border-rose-200 rounded-xl text-xs text-rose-700 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{queryError}</span>
              </div>
              <button
                type="button"
                onClick={() => checkHealth()}
                className="inline-flex items-center gap-1 text-2xs font-semibold px-2.5 py-1 bg-white border border-rose-300 rounded-lg hover:bg-rose-100/50 cursor-pointer"
              >
                <RefreshCw className="w-3 h-3" />
                Thử lại
              </button>
            </div>
          )}

          <div className="max-w-3xl mx-auto">
            <div className="relative flex items-end gap-2 bg-[#f1f5f9] rounded-2xl border border-slate-200 focus-within:border-blue-400 focus-within:bg-white focus-within:shadow-md transition-all p-2.5">
              <textarea
                ref={inputRef}
                value={inputQuestion}
                onChange={(e) => setInputQuestion(e.target.value)}
                onKeyDown={handleKeyDown}
                disabled={isLoading}
                rows={1}
                placeholder={currentUser?.privileges?.inputPlaceholder || 'Hỏi bất kỳ điều gì về quy chế, quy định pháp luật hoặc thủ tục mua sắm...'}
                className="flex-1 resize-none bg-transparent py-1.5 px-2 text-sm text-slate-800 placeholder:text-slate-400 focus:outline-hidden max-h-36 min-h-[38px]"
              />

              <button
                type="button"
                onClick={() => handleSend()}
                disabled={isLoading || !inputQuestion.trim()}
                className="p-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-medium shadow-xs disabled:opacity-30 disabled:hover:bg-blue-600 transition-colors shrink-0 cursor-pointer"
                title="Gửi câu hỏi"
              >
                {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
              </button>
            </div>

            <div className="text-center mt-2">
              <span className="text-3xs text-slate-400">
                Nhấn <b>Enter</b> để gửi câu hỏi, <b>Shift + Enter</b> để xuống dòng. Trợ lý chỉ trả lời khi có đủ căn cứ pháp lý trong kho tri thức.
              </span>
            </div>
          </div>
        </div>

        {/* Telemetry Footer (Chỉ hiển thị cho Kỹ sư LLMOps / Admin) */}
        <TelemetryBar
          lastMeta={lastMeta}
          runtimeVersion={runtimeVersion}
          isReady={isReady}
          isAdmin={currentUser?.privileges?.canViewTelemetry || false}
        />
      </div>
    </div>
  );
};
