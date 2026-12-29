import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, fmt } from '../api.js';
import { StatusBadge } from '../components/Layout.jsx';
import { useConfirm } from '../components/Dialog.jsx';

export default function AdminRooms() {
  const [rooms, setRooms] = useState([]);
  const [err, setErr] = useState('');
  const [ok, setOk] = useState('');
  const nav = useNavigate();
  const confirm = useConfirm();
  const charger = () => api.get('/api/admin/rooms').then(setRooms).catch((e) => setErr(e.message));
  useEffect(() => { charger(); }, []);
  // Suppression définitive (impossible pendant une réunion en cours : le bouton est alors masqué)
  const supprimer = async (r) => {
    if (!(await confirm({
      titre: `Supprimer « ${r.nom} » ?`,
      message: 'La salle et tout ce qui s’y rattache sont effacés : réunions passées, présences, enregistrements et fichiers partagés. ' + (r.nb_invites ? 'Les invités d’une réunion à venir recevront un e-mail d’annulation. ' : '') + 'Cette action ne peut pas être annulée.',
      confirmer: 'Supprimer la salle de réunion', danger: true
    }))) return;
    setErr(''); setOk('');
    try { await api.del(`/api/rooms/${r.id}`); setOk(`Salle de réunion « ${r.nom} » supprimée.`); charger(); } catch (e) { setErr(e.message); }
  };

  return (
    <>
      <div className="page-head">
        <div><h1>Salles de réunions</h1><p>Toutes les salles de réunions, quel que soit leur organisateur</p></div>
        <Link to="/admin/salons/nouveau" className="btn primary">+ Créer une salle de réunion</Link>
      </div>
      {err && <div className="error">{err}</div>}
      {ok && <div className="notice" role="status">{ok}</div>}
      <section className="card flush">
        <table className="t t-pile">
          <thead><tr><th>Salle de réunion</th><th>Statut</th><th>Quand</th><th>Organisateur</th><th>Invités</th><th>Actions</th></tr></thead>
          <tbody>
            {rooms.length === 0 && <tr><td colSpan={6} className="muted vide">Aucune salle de réunion.</td></tr>}
            {rooms.map((r) => (
              <tr key={r.id}>
                <td className="pile-plein"><b>{r.nom}</b><span className="sub">{r.description}</span></td>
                <td data-label="Statut"><StatusBadge statut={r.statut} /></td>
                <td data-label="Quand">{r.statut === 'en_cours' ? fmt.depuis(r.en_cours_depuis) : r.debut ? fmt.short(r.debut) : r.type === 'immediat' ? 'À démarrer' : 'Toujours ouvert'}</td>
                <td data-label="Organisateur">{r.organisateur.nom}</td>
                <td data-label="Invités">{r.nb_invites}</td>
                <td className="pile-actions"><div className="acts">
                  <button className="btn small" onClick={() => nav(`/admin/salons/${r.id}/modifier`)}>Modifier</button>
                  <button className="btn small primary" onClick={() => nav(`/reunion/${r.id}`)}>{r.statut === 'en_cours' ? 'Gérer' : 'Démarrer'}</button>
                  {r.statut !== 'en_cours' && <button className="btn small danger" onClick={() => supprimer(r)}>Supprimer</button>}
                </div></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
