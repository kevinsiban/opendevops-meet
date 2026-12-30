import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, fmt } from '../api.js';

// « Mes classes » : celles que j'anime (formateur, administrateur) et celles où je suis inscrit
export default function Classes() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { api.get('/api/classes').then(setData).catch((e) => setErr(e.message)); }, []);
  const classes = data?.classes || [];
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Mes classes</h1>
          <p>{data?.peut_creer ? 'Les classes virtuelles que vous animez et celles où vous êtes inscrit' : 'Les classes virtuelles où vous êtes inscrit'}</p>
        </div>
        {data?.peut_creer && <div className="page-actions"><Link to="/classes/nouvelle" className="btn primary grand">Nouvelle classe</Link></div>}
      </div>
      {err && <div className="error">{err}</div>}
      {!data && !err && <div className="waiting"><div className="spinner" /></div>}
      {data && classes.length === 0 && (
        <div className="empty">{data.peut_creer ? 'Aucune classe pour l’instant. Créez-en une avec « Nouvelle classe ».' : 'Vous n’êtes inscrit à aucune classe pour l’instant.'}</div>
      )}
      <div className="rooms">
        {classes.map((c) => (
          <article key={c.id} className={`room-card classe-card ${c.prochaine?.en_cours ? 'live' : ''}`}>
            <div className="top">
              <span className={`badge ${c.role === 'formateur' ? '' : 'prog'}`}>{c.role === 'formateur' ? 'Vous animez' : 'Apprenant'}</span>
              {c.prochaine?.en_cours && <span className="badge live">Session en cours</span>}
            </div>
            <h3 style={{ margin: '8px 0 4px' }}>{c.nom}</h3>
            <p className="muted small" style={{ margin: 0 }}>
              {c.nb_terminees} / {c.nb_seances} sessions · formateur : {c.formateur}{c.role === 'formateur' ? ` · ${c.nb_apprenants} apprenant${c.nb_apprenants > 1 ? 's' : ''}` : ''}
            </p>
            <p className="small" style={{ margin: '10px 0 0' }}>
              {c.prochaine ? <>Prochaine session : <b>{fmt.jourHeure(c.prochaine.debut, c.prochaine.duree_min)}</b></> : 'Aucune session à venir'}
            </p>
            <div style={{ marginTop: 14 }}><Link className="btn" to={`/classes/${c.id}`}>Ouvrir la classe</Link></div>
          </article>
        ))}
      </div>
    </div>
  );
}
