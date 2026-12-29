import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, fmt } from '../api.js';

// Administration : toutes les classes virtuelles, quel que soit leur formateur
export default function AdminClasses() {
  const [classes, setClasses] = useState(null);
  const [err, setErr] = useState('');
  const nav = useNavigate();
  useEffect(() => { api.get('/api/classes').then((d) => setClasses(d.classes)).catch((e) => setErr(e.message)); }, []);

  return (
    <>
      <div className="page-head">
        <div><h1>Classes virtuelles</h1><p>Toutes les classes, quel que soit leur formateur</p></div>
        <Link to="/classes/nouvelle" className="btn primary">+ Créer une classe</Link>
      </div>
      {err && <div className="error">{err}</div>}
      <section className="card flush">
        <table className="t">
          <thead><tr><th>Classe</th><th>Formateur</th><th>Apprenants</th><th>Séances</th><th>Prochaine séance</th><th>Actions</th></tr></thead>
          <tbody>
            {classes && classes.length === 0 && <tr><td colSpan={6} className="muted">Aucune classe.</td></tr>}
            {(classes || []).map((c) => (
              <tr key={c.id}>
                <td><b>{c.nom}</b>{c.description && <span className="sub">{c.description}</span>}</td>
                <td>{c.formateur}</td>
                <td>{c.nb_apprenants}</td>
                <td>{c.nb_terminees} / {c.nb_seances}</td>
                <td>{c.prochaine?.en_cours ? <span className="badge live">En cours</span> : c.prochaine ? fmt.short(c.prochaine.debut) : <span className="muted">Aucune</span>}</td>
                <td><div style={{ display: 'flex', gap: 6 }}>
                  <button className="btn small" onClick={() => nav(`/classes/${c.id}/modifier`)}>Modifier</button>
                  <button className="btn small primary" onClick={() => nav(`/classes/${c.id}`)}>Ouvrir</button>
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
