import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, colorFor, fmt } from '../api.js';
import { useAuth } from '../auth.jsx';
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

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 style={{ fontSize: 34 }}>Mes salons</h1>
          <p>{canCreate ? 'Les salons que vous organisez' : 'Les réunions auxquelles vous êtes invité'}{live ? ` · ${live} en cours` : ''}</p>
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          <input className="input" style={{ minWidth: 260 }} placeholder="Rechercher un salon" aria-label="Rechercher un salon" value={q} onChange={(e) => setQ(e.target.value)} />
          {canCreate && <Link to="/salons/nouveau" className="btn primary">+ Nouveau salon</Link>}
        </div>
      </div>

      <div className="chips" role="group" aria-label="Filtrer">
        {FILTRES.map(([k, label]) => (
          <button key={k} className={`chip ${filtre === k ? 'on' : ''}`} onClick={() => setFiltre(k)}>
            {label} · {k === 'tous' ? (rooms || []).length : count(k)}
          </button>
        ))}
      </div>

      {err && <div className="error">{err}</div>}
      {rooms && shown.length === 0 && (
        <div className="empty">
          {canCreate ? 'Aucun salon pour l’instant. Créez-en un avec « Nouveau salon ».' : 'Vous n’êtes invité à aucune réunion pour l’instant.'}
        </div>
      )}

      <div className="rooms">
        {shown.map((r) => (
          <article key={r.id} className="room-card">
            <div className="top">
              <StatusBadge statut={r.statut} />
              <span>{r.statut === 'en_cours' ? fmt.depuis(r.en_cours_depuis) : r.debut ? fmt.date(r.debut) : r.type === 'immediat' ? 'À démarrer' : 'Toujours ouvert'}</span>
            </div>
            <h3>{r.nom}</h3>
            <p>{r.description || (r.peut_gerer ? '' : `Organisé par ${r.organisateur.nom}`)}</p>
            <div className="bottom">
              <div className="avatars">
                {r.invites_initiales.map((i, k) => <span key={k} className="avatar" style={{ background: colorFor(i + k) }}>{i}</span>)}
              </div>
              <span className="grow">{r.nb_invites} invité{r.nb_invites > 1 ? 's' : ''}</span>
              {r.peut_gerer && <button className="btn small" title="Copier le lien d’invitation" onClick={() => copy(r)}>{copied === r.id ? 'Copié' : 'Lien'}</button>}
              {r.peut_gerer && <button className="btn small" onClick={() => nav(`/salons/${r.id}/modifier`)}>Modifier</button>}
              {r.peut_gerer
                ? <button className="btn small primary" onClick={() => nav(`/reunion/${r.id}`)}>{r.statut === 'en_cours' ? 'Rejoindre' : 'Démarrer'}</button>
                : <button className={`btn small ${r.statut === 'en_cours' ? 'primary' : 'dark'}`} onClick={() => nav(`/reunion/${r.id}`)}>{r.statut === 'en_cours' ? 'Rejoindre' : 'Ouvrir'}</button>}
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
