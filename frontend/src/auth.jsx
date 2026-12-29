import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { api } from './api.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(undefined); // undefined : chargement ; null : déconnecté

  const refresh = useCallback(async () => {
    try {
      setUser(await api.get('/api/auth/me'));
    } catch {
      setUser(null);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  const login = async (identifiant, mot_de_passe) => {
    const u = await api.post('/api/auth/login', { identifiant, mot_de_passe });
    setUser(u);
    return u;
  };
  const logout = async () => {
    await api.post('/api/auth/logout');
    setUser(null);
  };

  return <AuthContext.Provider value={{ user, setUser, login, logout, refresh }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);

export function RequireAuth({ children, role }) {
  const { user } = useAuth();
  const loc = useLocation();
  if (user === undefined) return <div className="waiting"><div className="spinner" /></div>;
  if (!user) return <Navigate to={`/connexion?suite=${encodeURIComponent(loc.pathname)}`} replace />;
  if (role === 'admin' && user.role !== 'admin') return <Navigate to="/" replace />;
  if (role === 'organisateur' && !['organisateur', 'admin'].includes(user.role)) return <Navigate to="/" replace />;
  if (role === 'formateur' && !['organisateur', 'formateur', 'admin'].includes(user.role)) return <Navigate to="/classes" replace />;
  return children;
}
