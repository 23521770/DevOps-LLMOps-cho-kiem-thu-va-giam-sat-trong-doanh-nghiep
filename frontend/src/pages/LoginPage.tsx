import React, { useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { Building2, ArrowRight, ShieldCheck, UserCheck } from 'lucide-react';

export const LoginPage: React.FC = () => {
  const { login, allUsers } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('demo@123');
  const [error, setError] = useState('');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim()) {
      setError('Vui lòng nhập tên tài khoản.');
      return;
    }
    const success = login(username);
    if (!success) {
      setError('Tên đăng nhập không tồn tại trong danh sách nhân viên.');
    }
  };

  const handleQuickLogin = (uname: string) => {
    login(uname);
  };

  return (
    <div className="min-h-screen bg-linear-to-br from-slate-900 via-slate-850 to-blue-950 flex items-center justify-center p-4">
      <div className="max-w-4xl w-full grid md:grid-cols-5 gap-6 bg-white rounded-2xl shadow-2xl overflow-hidden border border-slate-200">
        
        {/* Cột trái: Form đăng nhập chuẩn */}
        <div className="md:col-span-2 p-6 sm:p-8 flex flex-col justify-between border-b md:border-b-0 md:border-r border-slate-100 bg-white">
          <div>
            <div className="flex items-center gap-2.5 text-blue-600 mb-6">
              <div className="w-10 h-10 rounded-xl bg-blue-600 text-white flex items-center justify-center shadow-md shadow-blue-500/20">
                <Building2 className="w-6 h-6" />
              </div>
              <div>
                <div className="font-bold text-slate-900 leading-tight">RAG Enterprise</div>
                <div className="text-2xs text-slate-500">Hệ thống Trợ lý Doanh nghiệp</div>
              </div>
            </div>

            <h2 className="text-xl font-bold text-slate-900 tracking-tight">Đăng nhập Nhân viên</h2>
            <p className="text-xs text-slate-500 mt-1 mb-6">
              Tra cứu chính sách, văn bản pháp lý và thủ tục quy chế mua sắm nội bộ.
            </p>

            <form onSubmit={handleSubmit} className="space-y-4">
              {error && (
                <div className="p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-xs text-rose-700">
                  {error}
                </div>
              )}

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Tài khoản nhân viên</label>
                <input
                  type="text"
                  value={username}
                  onChange={(e) => {
                    setUsername(e.target.value);
                    setError('');
                  }}
                  placeholder="Ví dụ: nv_muahang, nv_phapche..."
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-hidden focus:ring-2 focus:ring-blue-500 focus:border-transparent transition"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Mật khẩu</label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-hidden focus:ring-2 focus:ring-blue-500 focus:border-transparent transition"
                />
                <span className="text-3xs text-slate-400 mt-1 block">Mật khẩu demo: demo@123</span>
              </div>

              <button
                type="submit"
                className="w-full py-2.5 px-4 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-semibold shadow-md shadow-blue-500/20 transition-all flex items-center justify-center gap-2"
              >
                <span>Vào phiên làm việc</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>
          </div>

          <div className="mt-6 pt-4 border-t border-slate-100 flex items-center gap-2 text-2xs text-slate-400">
            <ShieldCheck className="w-4 h-4 text-emerald-600" />
            <span>Xác thực giả lập phục vụ kiểm thử LLMOps</span>
          </div>
        </div>

        {/* Cột phải: Chọn nhanh vai trò (Quick 1-Click Cards) */}
        <div className="md:col-span-3 p-6 sm:p-8 bg-slate-50 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 mb-3">
              <UserCheck className="w-5 h-5 text-indigo-600" />
              <h3 className="font-bold text-sm text-slate-900">Hoặc chọn nhanh Tài khoản mẫu (1-Click Login):</h3>
            </div>
            <p className="text-2xs text-slate-500 mb-4">
              Nhấn vào từng vai trò bên dưới để kiểm thử ngay quyền hạn và góc nhìn nghiệp vụ tương ứng:
            </p>

            <div className="space-y-2.5">
              {allUsers.map((user) => (
                <div
                  key={user.id}
                  onClick={() => handleQuickLogin(user.username)}
                  className="p-3 bg-white hover:bg-blue-50/60 border border-slate-200 hover:border-blue-300 rounded-xl shadow-2xs hover:shadow-xs transition-all cursor-pointer flex items-center justify-between group"
                >
                  <div className="flex items-center gap-3">
                    <span className="text-2xl p-1 bg-slate-100 rounded-lg group-hover:bg-blue-100 transition-colors">
                      {user.avatar}
                    </span>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-xs text-slate-900 group-hover:text-blue-700">
                          {user.fullName}
                        </span>
                        <span className="text-3xs px-2 py-0.5 bg-slate-100 text-slate-600 rounded font-medium">
                          {user.badge}
                        </span>
                      </div>
                      <div className="text-2xs text-slate-500 mt-0.5">{user.department}</div>
                      <div className="text-3xs text-slate-400 mt-1 line-clamp-1">{user.description}</div>
                    </div>
                  </div>

                  <span className="text-xs font-semibold text-blue-600 opacity-0 group-hover:opacity-100 transition-opacity ml-2 shrink-0">
                    Chọn →
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="mt-4 text-3xs text-slate-400 text-center">
            Đồ án NT548 Nhóm 5 — Nền tảng LLMOps cho kiểm thử và giám sát trong doanh nghiệp
          </div>
        </div>

      </div>
    </div>
  );
};
