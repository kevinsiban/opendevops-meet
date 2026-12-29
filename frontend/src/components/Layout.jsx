import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { ROLE_LABEL, colorFor, initials } from '../api.js';
import { useAuth } from '../auth.jsx';
import { useConfirm } from './Dialog.jsx';

export function Logo({ height = 26 }) {
  return <img src="/logo.svg" alt="OpenDevOps" className="logo" style={{ height }} />;
}

// Marque des pages utilisateur : pictogramme caméra et nom
export function Marque({ court = false }) {
  return (
    <span className="marque">
      <span className="marque-picto" aria-hidden="true">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="6" width="12" height="12" rx="2" /><path d="M15 10l6-3v10l-6-3" /></svg>
      </span>
      <span className="marque-nom">{court ? <span className="marque-court">Meet</span> : <>OpenDevOps <span>Meet</span></>}</span>
    </span>
  );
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
  const loc = useLocation();
  const confirm = useConfirm();
  const [menu, setMenu] = useState(false);
  useEffect(() => { setMenu(false); }, [loc.pathname]);
  const quit = async () => {
    if (!(await confirm({ titre: 'Se déconnecter ?', message: 'Vous devrez saisir à nouveau votre identifiant et votre mot de passe pour revenir.', confirmer: 'Se déconnecter' }))) return;
    await logout(); nav('/connexion');
  };
  return (
    <header className="topbar">
      <Marque />
      <nav aria-label="Navigation principale" className="topbar-nav">
        <NavLink to="/" end>Mes salles de réunions</NavLink>
        <NavLink to="/classes">Mes classes</NavLink>
        {user?.role === 'admin' && <NavLink to="/admin">Administration</NavLink>}
      </nav>
      {user && (
        <div className="me">
          <Avatar name={user.nom} size={32} />
          <span className="who">{user.nom}</span>
          <button className="btn" onClick={quit}>Déconnexion</button>
        </div>
      )}
      {user && (
        <button className="menu-btn" aria-label="Menu" aria-expanded={menu} onClick={() => setMenu((v) => !v)}>
          <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
        </button>
      )}
      {user && menu && (
        <div className="menu-mobile">
          <div className="menu-qui"><Avatar name={user.nom} size={32} /><span>{user.nom}<small>{ROLE_LABEL[user.role]}</small></span></div>
          <NavLink to="/" end>Mes salles de réunions</NavLink>
          <NavLink to="/classes">Mes classes</NavLink>
          {user.role === 'admin' && <NavLink to="/admin">Administration</NavLink>}
          <button onClick={quit}>Déconnexion</button>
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
  classes: <path d="M2 9l10-5 10 5-10 5zM6 11v5c0 1.7 2.7 3 6 3s6-1.3 6-3v-5M22 9v6" />,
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
        <NavLink to="/admin/salons"><Icon name="salons" /><span>Salles de réunions</span></NavLink>
        <NavLink to="/admin/classes"><Icon name="classes" /><span>Classes virtuelles</span></NavLink>
        <NavLink to="/admin/comptes"><Icon name="comptes" /><span>Comptes</span></NavLink>
        <NavLink to="/admin/historique"><Icon name="historique" /><span>Historique</span></NavLink>
        <NavLink to="/admin/parametres"><Icon name="parametres" /><span>Paramètres</span></NavLink>
        <div className="spacer" />
        <div className="foot">
          <NavLink to="/" end className="retour">← Mes salles de réunions</NavLink>
          <NavLink to="/classes" end className="retour">← Mes classes</NavLink>
          <button onClick={quit}>Déconnexion</button>
        </div>
      </aside>
      <main><Outlet /></main>
    </div>
  );
}

export function StatusBadge({ statut }) {
  if (statut === 'en_cours') return <span className="badge live">En cours</span>;
  if (statut === 'permanent') return <span className="badge">Permanent</span>;
  if (statut === 'termine') return <span className="badge">Terminé</span>;
  if (statut === 'immediat') return <span className="badge prog">Immédiat</span>;
  return <span className="badge prog">Programmé</span>;
}
