import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, fmt } from '../api.js';
import { useAuth } from '../auth.jsx';
import { BandeauEnvois } from '../components/Envois.jsx';
import { StatusBadge } from '../components/Layout.jsx';

const FILTRES = [
  ['tous', 'Tous'], ['en_cours', 'En cours'], ['programme', 'Programmés'], ['permanent', 'Permanents'],
];

export default function Rooms() {
  const { user } = useAuth();
  const nav = useNavigate();
  const [rooms, setRooms] = useState(null);
  const [err, setErr] = useState('');
  const [q, setQ] = useState('');
  const [filtre, setFiltre] = useState('tous');
  const [copied, setCopied] = useState(null);
  const [menu, setMenu] = useState(null);
  const canCreate = ['organisateur', 'admin'].includes(user.role);

  const load = () => api.get('/api/rooms').then(setRooms).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, []);

  const shown = useMemo(() => (rooms || []).filter((r) =>
    (filtre === 'tous' || r.statut === filtre) && r.nom.toLowerCase().includes(q.toLowerCase())), [rooms, filtre, q]);
  const count = (k) => (rooms || []).filter((r) => r.statut === k).length;
  const live = count('en_cours');

  const copy = async (r) => {
    await navigator.clipboard.writeText(r.lien);
    setCopied(r.id);
    setTimeout(() => setCopied(null), 1500);
  };

  const quand = (r) => (r.statut === 'en_cours' ? fmt.ecoule(r.en_cours_depuis) : r.debut ? fmt.jourHeure(r.debut) : r.type === 'immediat' ? 'À démarrer' : 'Toujours ouvert');
  const nbInvites = (r) => `${r.nb_invites} invité${r.nb_invites > 1 ? 's' : ''}`;
  const ouvrir = (r) => nav(`/reunion/${r.id}`);
  const action = (r) => (r.statut === 'en_cours' ? 'Rejoindre' : r.peut_gerer ? 'Démarrer' : 'Ouvrir');

  return (
    <div className={`page salons-page ${canCreate ? 'avec-barre' : ''}`}>
      <div className="page-head">
        <div>
          <h1>Mes salles de réunions</h1>
          <p>{canCreate ? 'Les salles de réunions que vous organisez' : 'Les réunions auxquelles vous êtes invité'}{live ? <> · <b className="txt-vert">{live} en cours</b></> : ''}</p>
        </div>
        <div className="page-actions">
          <label className="recherche">
            <span className="sr-only">Rechercher une salle de réunion</span>
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#616161" strokeWidth="2" strokeLinecap="round"><circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" /></svg>
            <input type="search" placeholder="Rechercher une salle de réunion" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
          {canCreate && <Link to="/salons/nouveau" className="btn primary grand nouveau-haut"><Plus />Nouvelle salle de réunion</Link>}
        </div>
      </div>

      {canCreate && <BandeauEnvois />}
      <div className="chips" role="group" aria-label="Filtrer">
        {FILTRES.map(([k, label]) => (
          <button key={k} className={`chip ${filtre === k ? 'on' : ''}`} aria-pressed={filtre === k} onClick={() => setFiltre(k)}>
            {label} · {k === 'tous' ? (rooms || []).length : count(k)}
          </button>
        ))}
      </div>

      {err && <div className="error">{err}</div>}
      {rooms && shown.length === 0 && (
        <div className="empty">
          {canCreate ? 'Aucune salle de réunion pour l’instant. Créez-en une avec « Nouvelle salle de réunion ».' : 'Vous n’êtes invité à aucune réunion pour l’instant.'}
        </div>
      )}

      <div className="rooms">
        {shown.map((r) => (
          <article key={r.id} className={`room-card ${r.statut === 'en_cours' ? 'live' : ''}`}>
            <div className="top">
              <StatusBadge statut={r.statut} />
              <span>{quand(r)}</span>
            </div>
            <h3>{r.nom}</h3>
            <p>{r.description || (r.peut_gerer ? '' : `Organisé par ${r.organisateur.nom}`)}</p>
            <div className="bottom">
              <span className="grow">{nbInvites(r)}</span>
              {r.peut_gerer && <button className="btn sec-large" title="Copier le lien d’invitation" onClick={() => copy(r)}>{copied === r.id ? 'Copié' : 'Lien'}</button>}
              {r.peut_gerer && <button className="btn sec-large" onClick={() => nav(`/salons/${r.id}/modifier`)}>Modifier</button>}
              {r.peut_gerer && (
                <span className="plus-wrap">
                  <button className="btn plus" aria-label={`Plus d’actions pour ${r.nom}`} aria-expanded={menu === r.id} onClick={() => setMenu(menu === r.id ? null : r.id)}>
                    <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="#424242"><circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" /></svg>
                  </button>
                  {menu === r.id && (
                    <span className="plus-menu" role="menu">
                      <button role="menuitem" onClick={() => { copy(r); setMenu(null); }}>{copied === r.id ? 'Lien copié' : 'Copier le lien d’invitation'}</button>
                      <button role="menuitem" onClick={() => nav(`/salons/${r.id}/modifier`)}>Modifier la salle de réunion</button>
                    </span>
                  )}
                </span>
              )}
              <button className={`btn ${r.statut === 'en_cours' ? 'vert' : r.peut_gerer ? 'primary' : 'dark'}`} onClick={() => ouvrir(r)}>{action(r)}</button>
            </div>
          </article>
        ))}
      </div>
      {canCreate && (
        <div className="barre-bas">
          <Link to="/salons/nouveau" className="btn primary block grand"><Plus />Nouvelle salle de réunion</Link>
        </div>
      )}
    </div>
  );
}

function Plus() {
  return <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round"><path d="M12 5v14M5 12h14" /></svg>;
}
