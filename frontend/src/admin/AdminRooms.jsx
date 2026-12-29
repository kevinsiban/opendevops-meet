import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, fmt } from '../api.js';
import { StatusBadge } from '../components/Layout.jsx';

export default function AdminRooms() {
  const [rooms, setRooms] = useState([]);
  const [err, setErr] = useState('');
  const nav = useNavigate();
  useEffect(() => { api.get('/api/admin/rooms').then(setRooms).catch((e) => setErr(e.message)); }, []);

  return (
    <>
      <div className="page-head">
        <div><h1>Salles de réunions</h1><p>Toutes les salles de réunions, quel que soit leur organisateur</p></div>
        <Link to="/admin/salons/nouveau" className="btn primary">+ Créer une salle de réunion</Link>
      </div>
      {err && <div className="error">{err}</div>}
      <section className="card flush">
        <table className="t">
          <thead><tr><th>Salle de réunion</th><th>Statut</th><th>Quand</th><th>Organisateur</th><th>Invités</th><th>Actions</th></tr></thead>
          <tbody>
            {rooms.length === 0 && <tr><td colSpan={6} className="muted">Aucune salle de réunion.</td></tr>}
            {rooms.map((r) => (
              <tr key={r.id}>
                <td><b>{r.nom}</b><span className="sub">{r.description}</span></td>
                <td><StatusBadge statut={r.statut} /></td>
                <td>{r.statut === 'en_cours' ? fmt.depuis(r.en_cours_depuis) : r.debut ? fmt.short(r.debut) : r.type === 'immediat' ? 'À démarrer' : 'Toujours ouvert'}</td>
                <td>{r.organisateur.nom}</td>
                <td>{r.nb_invites}</td>
                <td><div style={{ display: 'flex', gap: 6 }}>
                  <button className="btn small" onClick={() => nav(`/admin/salons/${r.id}/modifier`)}>Modifier</button>
                  <button className="btn small primary" onClick={() => nav(`/reunion/${r.id}`)}>{r.statut === 'en_cours' ? 'Gérer' : 'Démarrer'}</button>
                </div></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
