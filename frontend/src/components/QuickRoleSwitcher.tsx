import type React from 'react';
import { useAuth } from '../context/AuthContext';
import { Users } from 'lucide-react';

export const QuickRoleSwitcher: React.FC = () => {
  const { currentUser, switchUser, allUsers } = useAuth();

  return (
    <div className="flex items-center gap-2 bg-slate-100 hover:bg-slate-200/80 px-2.5 py-1 rounded-lg border border-slate-300 text-xs transition-colors">
      <Users className="w-3.5 h-3.5 text-slate-500 shrink-0" />
      <span className="text-slate-500 font-medium hidden sm:inline">Chuyển vai trò:</span>
      <select
        value={currentUser?.id || ''}
        onChange={(e) => switchUser(e.target.value)}
        className="bg-transparent text-slate-800 font-medium focus:outline-hidden cursor-pointer"
        title="Chuyển đổi nhanh vai trò để kiểm thử phân quyền (Demo Switcher)"
      >
        {allUsers.map((u) => (
          <option key={u.id} value={u.id}>
            {u.avatar} {u.fullName} ({u.badge})
          </option>
        ))}
      </select>
    </div>
  );
};
