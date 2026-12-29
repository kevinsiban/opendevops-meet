import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, fmt } from '../api.js';

function Gauge({ label, value, pct, color }) {
  return (
    <div className="gauge">
      <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>{label}</span><b>{value}</b></div>
      <div className="bar"><i style={{ width: `${Math.min(100, pct || 0)}%`, background: color }} /></div>
    </div>
  );
}

const DOT = { invite: '#669933', reunion: '#FF6600', salon: '#B34700', compte: '#5A5850', parametres: '#4A6B8A' };

export default function Dashboard() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState('');
  const nav = useNavigate();

  useEffect(() => {
    const load = () => api.get('/api/admin/dashboard').then(setD).catch((e) => setErr(e.message));
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, []);

  if (err) return <div className="error">{err}</div>;
  if (!d) return <div className="waiting"><div className="spinner" /></div>;
  const r = d.ressources;
  return (
    <>
      <div className="page-head">
        <div><h1>Tableau de bord</h1><p>Activité en direct et état du serveur de visioconférence</p></div>
        <span className="badge live">Serveur opérationnel</span>
      </div>
      <div className="kpis">
        <div className="kpi"><div className="l">Salles de réunions en cours</div><div className="v">{d.salons_en_cours}</div><div className="s">sur {d.salons_actifs} salons actifs</div></div>
        <div className="kpi"><div className="l">Participants connectés</div><div className="v">{d.participants_connectes}</div><div className="s">dont {d.invites_connectes} invité{d.invites_connectes > 1 ? 's' : ''} externe{d.invites_connectes > 1 ? 's' : ''}</div></div>
        <div className="kpi"><div className="l">Heures de réunion ce mois</div><div className="v">{String(d.heures_mois).replace('.', ',')} h</div><div className="s">{d.reunions_mois} réunion{d.reunions_mois > 1 ? 's' : ''}</div></div>
        <div className="kpi"><div className="l">Enregistrements stockés</div><div className="v">{String(d.enregistrements.taille_go).replace('.', ',')} Go</div><div className="s">{d.enregistrements.nombre} fichier{d.enregistrements.nombre > 1 ? 's' : ''} · supprimés après 7 jours</div></div>
      </div>
      <div className="row">
        <section className="card flush wide">
          <div className="card-head" style={{ padding: '18px 22px' }}><h2>Salles de réunions en cours</h2><Link to="/admin/salons" className="small">Toutes les salles de réunions</Link></div>
          <table className="t">
            <thead><tr><th>Salle de réunion</th><th>Participants</th><th>Durée</th><th>Organisateur</th><th /></tr></thead>
            <tbody>
              {d.en_cours.length === 0 && <tr><td colSpan={5} className="muted">Aucune réunion en cours.</td></tr>}
              {d.en_cours.map((m) => (
                <tr key={m.room_id}>
                  <td style={{ fontWeight: 600 }}>{m.nom}</td>
                  <td>{m.presents} / {m.max}</td>
                  <td>{fmt.depuis(m.depuis).replace('Depuis ', '')}</td>
                  <td>{m.organisateur}</td>
                  <td><button className="btn small" onClick={() => nav(`/reunion/${m.room_id}`)}>Gérer</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <section className="card">
          <h2>Ressources du serveur</h2>
          <Gauge label="Processeur (charge)" value={r.cpu == null ? '—' : `${r.cpu} %`} pct={r.cpu} color="#669933" />
          <Gauge label="Mémoire" value={r.memoire ? `${r.memoire.utilise_go} / ${r.memoire.total_go} Go` : '—'} pct={r.memoire ? (100 * r.memoire.utilise_go) / r.memoire.total_go : 0} color="#669933" />
          <Gauge label="Disque des données" value={r.disque ? `${r.disque.utilise_go} / ${r.disque.total_go} Go` : '—'} pct={r.disque ? (100 * r.disque.utilise_go) / r.disque.total_go : 0} color="#FF6600" />
          <p className="help" style={{ margin: 0 }}>Mesures de la machine qui héberge l’API, rafraîchies toutes les 10 secondes.</p>
        </section>
      </div>
      <section className="card">
        <h2>Activité récente</h2>
        <ul className="activity">
          {d.activite.length === 0 && <li className="muted">Rien pour l’instant.</li>}
          {d.activite.map((a, i) => (
            <li key={i}><time>{fmt.time(a.at)}</time><span className="dot" style={{ background: DOT[a.kind] }} />{a.texte}</li>
          ))}
        </ul>
      </section>
    </>
  );
}
