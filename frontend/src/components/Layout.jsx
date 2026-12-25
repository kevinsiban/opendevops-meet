import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { ROLE_LABEL, colorFor, initials } from '../api.js';
import { useAuth } from '../auth.jsx';
import { useConfirm } from './Dialog.jsx';

export function Logo({ height = 26 }) {
  return <img src="/logo.svg" alt="OpenDevOps" className="logo" style={{ height }} />;
}

export function Avatar({ name, size = 30 }) {
  return (
    <span className="avatar" aria-hidden="true" style={{ background: colorFor(name), width: size, height: size }}>
      {initials(name)}
    </span>
  );
}

export function TopBar() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const confirm = useConfirm();
  const quit = async () => {
    if (!(await confirm({ titre: 'Se déconnecter ?', message: 'Vous devrez saisir à nouveau votre identifiant et votre mot de passe pour revenir.', confirmer: 'Se déconnecter' }))) return;
    await logout(); nav('/connexion');
  };
  return (
    <header className="topbar">
      <div style={{ display: 'flex', alignItems: 'center', gap: 28 }}>
        <Logo />
        <nav aria-label="Navigation principale">
          <NavLink to="/" end>Mes salons</NavLink>
          {user?.role === 'admin' && <NavLink to="/admin">Administration</NavLink>}
        </nav>
      </div>
      {user && (
        <div className="me">
          <div className="who">{user.nom}<small>{ROLE_LABEL[user.role]}</small></div>
          <Avatar name={user.nom} size={36} />
          <button className="btn small" onClick={quit}>Déconnexion</button>
        </div>
      )}
    </header>
  );
}

export function UserLayout() {
  return (
    <div>
      <TopBar />
      <Outlet />
    </div>
  );
}

const ICONS = {
  tableau: <path d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z" />,
  salons: <path d="M3 7h12v10H3zM15 10l6-3v10l-6-3" />,
  comptes: <path d="M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21v-1a6 6 0 0 1 12 0v1M16 3.5a4 4 0 0 1 0 7M22 21v-1a6 6 0 0 0-4-5.6" />,
  historique: <path d="M12 7v5l3 2M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9z" />,
  parametres: <path d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />,
};

function Icon({ name }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ICONS[name]}
    </svg>
  );
}

export function AdminLayout() {
  const { logout } = useAuth();
  const nav = useNavigate();
  const confirm = useConfirm();
  const quit = async () => {
    if (!(await confirm({ titre: 'Se déconnecter ?', message: 'Vous devrez saisir à nouveau votre identifiant et votre mot de passe pour revenir.', confirmer: 'Se déconnecter' }))) return;
    await logout(); nav('/connexion');
  };
  return (
    <div className="admin">
      <aside className="side" aria-label="Administration">
        <div className="brand"><Logo height={24} /><small>Meet · Administration</small></div>
        <NavLink to="/admin" end><Icon name="tableau" /><span>Tableau de bord</span></NavLink>
        <NavLink to="/admin/salons"><Icon name="salons" /><span>Salons</span></NavLink>
        <NavLink to="/admin/comptes"><Icon name="comptes" /><span>Comptes</span></NavLink>
        <NavLink to="/admin/historique"><Icon name="historique" /><span>Historique</span></NavLink>
        <NavLink to="/admin/parametres"><Icon name="parametres" /><span>Paramètres</span></NavLink>
        <div className="spacer" />
        <div className="foot">
          <NavLink to="/" style={{ height: 'auto', padding: '6px 0', color: '#D9D6CF' }}>← Mes salons</NavLink>
          <button onClick={quit}>Déconnexion</button>
        </div>
      </aside>
      <main><Outlet /></main>
    </div>
  );
}

export function StatusBadge({ statut, debut, depuis }) {
  if (statut === 'en_cours') return <span className="badge live">En cours</span>;
  if (statut === 'permanent') return <span className="badge">Permanent</span>;
  if (statut === 'termine') return <span className="badge">Terminé</span>;
  if (statut === 'immediat') return <span className="badge prog">Immédiat</span>;
  return <span className="badge prog">Programmé</span>;
}
