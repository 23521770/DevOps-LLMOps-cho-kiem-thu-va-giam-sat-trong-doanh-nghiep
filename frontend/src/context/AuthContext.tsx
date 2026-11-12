import type React from 'react';
import { createContext, useContext, useState, useEffect } from 'react';
import type { MockUser } from '../types/user';
import { MOCK_USERS } from '../data/mockUsers';

interface AuthContextType {
  currentUser: MockUser | null;
  login: (username: string) => boolean;
  logout: () => void;
  switchUser: (userId: string) => void;
  allUsers: MockUser[];
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

const STORAGE_KEY = 'rag_portal_current_user_id';

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [currentUser, setCurrentUser] = useState<MockUser | null>(() => {
    const savedId = localStorage.getItem(STORAGE_KEY);
    if (savedId) {
      const found = MOCK_USERS.find(u => u.id === savedId);
      if (found) return found;
    }
    // Không tự đăng nhập. Người xem phải chủ động chọn một persona demo.
    return null;
  });

  useEffect(() => {
    if (currentUser) {
      localStorage.setItem(STORAGE_KEY, currentUser.id);
    } else {
      localStorage.removeItem(STORAGE_KEY);
    }
  }, [currentUser]);

  const login = (username: string): boolean => {
    const user = MOCK_USERS.find(u => u.username.toLowerCase() === username.trim().toLowerCase());
    if (user) {
      setCurrentUser(user);
      return true;
    }
    return false;
  };

  const logout = () => {
    setCurrentUser(null);
  };

  const switchUser = (userId: string) => {
    const user = MOCK_USERS.find(u => u.id === userId);
    if (user) {
      setCurrentUser(user);
    }
  };

  return (
    <AuthContext.Provider value={{ currentUser, login, logout, switchUser, allUsers: MOCK_USERS }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
