import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, fmt } from '../api.js';
import { useConfirm } from '../components/Dialog.jsx';

// Administration : toutes les classes virtuelles, quel que soit leur formateur
export default function AdminClasses() {
  const [classes, setClasses] = useState(null);
  const [err, setErr] = useState('');
  const nav = useNavigate();
  const confirm = useConfirm();
  const charger = () => api.get('/api/classes').then((d) => setClasses(d.classes)).catch((e) => setErr(e.message));
  useEffect(() => { charger(); }, []);
  const supprimer = async (c) => {
    if (!(await confirm({
      titre: `Supprimer définitivement « ${c.nom} » ?`,
      message: 'La classe et tout ce qui s’y rattache sont effacés : sessions, apprenants, émargement, supports et rediffusions. Les apprenants des sessions à venir sont prévenus par e-mail. Cette action ne peut pas être annulée.',
      confirmer: 'Supprimer définitivement', danger: true
    }))) return;
    setErr('');
    try { await api.del(`/api/classes/${c.id}/definitivement`); charger(); } catch (e) { setErr(e.message); }
  };

  return (
    <>
      <div className="page-head">
        <div><h1>Classes virtuelles</h1><p>Toutes les classes, quel que soit leur formateur</p></div>
        <Link to="/classes/nouvelle" className="btn primary">+ Créer une classe</Link>
      </div>
      {err && <div className="error">{err}</div>}
      <section className="card flush">
        <table className="t t-pile">
          <thead><tr><th>Classe</th><th>Formateur</th><th>Apprenants</th><th>Sessions</th><th>Prochaine session</th><th>Actions</th></tr></thead>
          <tbody>
            {classes && classes.length === 0 && <tr><td colSpan={6} className="muted vide">Aucune classe.</td></tr>}
            {(classes || []).map((c) => (
              <tr key={c.id}>
                <td className="pile-plein"><b>{c.nom}</b>{c.description && <span className="sub">{c.description}</span>}</td>
                <td data-label="Formateur">{c.formateur}</td>
                <td data-label="Apprenants">{c.nb_apprenants}</td>
                <td data-label="Sessions">{c.nb_terminees} / {c.nb_seances}</td>
                <td data-label="Prochaine session">{c.prochaine?.en_cours ? <span className="badge live">En cours</span> : c.prochaine ? fmt.short(c.prochaine.debut) : <span className="muted">Aucune</span>}</td>
                <td className="pile-actions"><div className="acts">
                  <button className="btn small" onClick={() => nav(`/classes/${c.id}/modifier`)}>Modifier</button>
                  <button className="btn small primary" onClick={() => nav(`/classes/${c.id}`)}>Ouvrir</button>
                  {c.peut_supprimer && <button className="btn small danger" onClick={() => supprimer(c)}>Supprimer</button>}
                </div></td>
              </tr>
            ))}
          </tbody>
        </table>
        {!classes && !err && <div className="waiting"><div className="spinner" /></div>}
      </section>
    </>
  );
}
