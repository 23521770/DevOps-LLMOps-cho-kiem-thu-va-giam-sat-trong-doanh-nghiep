import type React from 'react';
import { useState, useRef, useEffect } from 'react';
import { useAuth } from '../context/AuthContext';
import { LogOut, ChevronDown, ShieldCheck, Users, Check, Sparkles } from 'lucide-react';

export const UserMenu: React.FC = () => {
  const { currentUser, switchUser, allUsers, logout } = useAuth();
  const [isOpen, setIsOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  if (!currentUser) return null;

  // Màu sắc riêng cho từng vai trò để tạo điểm nhấn trực quan
  const getRoleColors = (role: string) => {
    switch (role) {
      case 'admin':
        return {
          pill: 'bg-purple-50 text-purple-700 border-purple-200',
          avatarBg: 'bg-purple-100 text-purple-800',
        };
      case 'legal':
        return {
          pill: 'bg-indigo-50 text-indigo-700 border-indigo-200',
          avatarBg: 'bg-indigo-100 text-indigo-800',
        };
      case 'manager':
        return {
          pill: 'bg-slate-100 text-slate-800 border-slate-200',
          avatarBg: 'bg-slate-200 text-slate-800',
        };
      default:
        return {
          pill: 'bg-blue-50 text-blue-700 border-blue-200',
          avatarBg: 'bg-blue-100 text-blue-800',
        };
    }
  };

  const currentColors = getRoleColors(currentUser.role);

  return (
    <div className="relative" ref={menuRef}>
      {/* Nút bấm Header: Thiết kế dạng Capsule hiện đại */}
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center gap-2.5 pl-3 pr-2 py-1.5 rounded-full bg-white hover:bg-slate-50 border border-slate-200 shadow-2xs hover:shadow-xs transition-all cursor-pointer group select-none"
      >
        <div className="text-left hidden sm:block">
          <div className="text-xs font-bold text-slate-800 group-hover:text-blue-600 transition-colors leading-tight">
            {currentUser.fullName}
          </div>
          <div className="text-3xs text-slate-400 font-medium leading-none mt-0.5">
            {currentUser.badge}
          </div>
        </div>

        <div className="w-8 h-8 rounded-full bg-linear-to-tr from-slate-100 to-slate-200 border border-slate-200 flex items-center justify-center text-base shadow-2xs shrink-0 group-hover:scale-105 transition-transform">
          {currentUser.avatar}
        </div>

        <ChevronDown
          className={`w-3.5 h-3.5 text-slate-400 group-hover:text-slate-600 transition-transform duration-150 ${
            isOpen ? 'rotate-180 text-blue-600' : ''
          }`}
        />
      </button>

      {/* Menu thả xuống (Dropdown Card) */}
      {isOpen && (
        <div className="absolute right-0 mt-2.5 w-84 bg-white rounded-2xl shadow-2xl border border-slate-200/90 py-2.5 z-50 animate-in fade-in zoom-in-95 duration-150 select-none overflow-hidden">

          {/* 1. Header Card: Hồ sơ nhân viên đang đăng nhập */}
          <div className="px-4 pb-3.5 pt-1.5 border-b border-slate-100">
            <div className="flex items-start gap-3">
              <div className="w-12 h-12 rounded-2xl bg-linear-to-br from-slate-50 to-blue-50 border border-slate-200 flex items-center justify-center text-2xl shadow-xs shrink-0">
                {currentUser.avatar}
              </div>

              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-1">
                  <div className="font-bold text-sm text-slate-900 truncate">
                    {currentUser.fullName}
                  </div>
                  <span className="text-3xs font-mono text-slate-400 bg-slate-100 px-1.5 py-0.5 rounded">
                    @{currentUser.username}
                  </span>
                </div>

                <div className="text-xs text-slate-500 truncate mt-0.5">
                  {currentUser.department}
                </div>

                <div className="mt-2 flex items-center gap-1.5">
                  <span
                    className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-3xs font-semibold border ${currentColors.pill}`}
                  >
                    <ShieldCheck className="w-3 h-3 shrink-0" />
                    <span>{currentUser.badge}</span>
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* 2. Mục Chuyển đổi vai trò kiểm thử */}
          <div className="px-3 pt-3 pb-2">
            <div className="flex items-center justify-between px-1 mb-2">
              <div className="flex items-center gap-1.5 text-3xs font-bold uppercase tracking-wider text-slate-400">
                <Users className="w-3.5 h-3.5 text-slate-400" />
                <span>Chuyển đổi vai trò thử nghiệm:</span>
              </div>
              <span className="text-3xs text-blue-600 font-semibold flex items-center gap-0.5">
                <Sparkles className="w-2.5 h-2.5" />
                5 Roles
              </span>
            </div>

            <div className="space-y-1">
              {allUsers.map((user) => {
                const isSelected = user.id === currentUser.id;
                const colors = getRoleColors(user.role);

                return (
                  <button
                    type="button"
                    key={user.id}
                    onClick={() => {
                      switchUser(user.id);
                      setIsOpen(false);
                    }}
                    className={`w-full flex items-center justify-between p-2 rounded-xl text-xs transition-all text-left cursor-pointer group ${
                      isSelected
                        ? 'bg-blue-50/90 text-blue-900 font-semibold border border-blue-200 shadow-2xs'
                        : 'text-slate-700 hover:bg-slate-50 hover:text-slate-900 border border-transparent'
                    }`}
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div
                        className={`w-7 h-7 rounded-lg flex items-center justify-center text-sm shrink-0 border border-slate-200/60 ${
                          isSelected ? 'bg-white shadow-2xs' : colors.avatarBg
                        }`}
                      >
                        {user.avatar}
                      </div>

                      <div className="truncate">
                        <div className="text-xs truncate font-medium">
                          {user.fullName}
                        </div>
                        <div className="text-3xs text-slate-400 truncate group-hover:text-slate-500">
                          {user.badge}
                        </div>
                      </div>
                    </div>

                    {isSelected ? (
                      <div className="w-5 h-5 rounded-full bg-blue-600 text-white flex items-center justify-center shrink-0 shadow-2xs">
                        <Check className="w-3 h-3 stroke-[2.5]" />
                      </div>
                    ) : (
                      <span className="text-3xs text-slate-400 opacity-0 group-hover:opacity-100 transition-opacity">
                        Đổi →
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          {/* 3. Nút Đăng xuất tài khoản */}
          <div className="px-3 pt-1 border-t border-slate-100">
            <button
              type="button"
              onClick={() => {
                setIsOpen(false);
                logout();
              }}
              className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-semibold text-rose-600 hover:text-rose-700 hover:bg-rose-50/80 transition-colors cursor-pointer group"
            >
              <LogOut className="w-4 h-4 text-rose-500 group-hover:-translate-x-0.5 transition-transform" />
              <span>Đăng xuất khỏi phiên làm việc</span>
            </button>
          </div>

        </div>
      )}
    </div>
  );
};
