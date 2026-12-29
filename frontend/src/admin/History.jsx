import { useEffect, useMemo, useState } from 'react';
import { api, fmt } from '../api.js';
import { RecordingLine } from '../components/Recording.jsx';

function monthOptions() {
  const out = [];
  const d = new Date();
  d.setDate(1);
  for (let i = 0; i < 12; i++) {
    const v = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
    out.push([v, d.toLocaleDateString('fr-FR', { month: 'long', year: 'numeric' })]);
    d.setMonth(d.getMonth() - 1);
  }
  return out;
}

export default function History() {
  const [rows, setRows] = useState([]);
  const [mois, setMois] = useState('');
  const [salon, setSalon] = useState('');
  const [sel, setSel] = useState(null);
  const [detail, setDetail] = useState(null);
  const [err, setErr] = useState('');
  const months = useMemo(monthOptions, []);

  useEffect(() => {
    const p = new URLSearchParams();
    if (mois) p.set('mois', mois);
    if (salon) p.set('room_id', salon);
    api.get(`/api/admin/history?${p}`).then((r) => { setRows(r); if (r[0]) setSel(r[0].id); else { setSel(null); setDetail(null); } }).catch((e) => setErr(e.message));
  }, [mois, salon]);

  useEffect(() => { if (sel) api.get(`/api/admin/history/${sel}`).then(setDetail).catch((e) => setErr(e.message)); }, [sel]);

  const salons = useMemo(() => [...new Map(rows.map((r) => [r.room_id, r.salon])).entries()], [rows]);

  return (
    <>
      <div className="page-head">
        <div><h1>Historique des réunions</h1><p>{rows.length} réunion{rows.length > 1 ? 's' : ''} · enregistrements téléchargeables 7 jours, puis supprimés</p></div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <label className="field">Période
            <select value={mois} onChange={(e) => setMois(e.target.value)}><option value="">Toutes</option>{months.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          </label>
          <label className="field">Salle de réunion
            <select value={salon} onChange={(e) => setSalon(e.target.value)}><option value="">Toutes les salles de réunions</option>{salons.map(([id, n]) => <option key={id} value={id}>{n}</option>)}</select>
          </label>
          <a className="btn" href="/api/admin/history.csv">Exporter en CSV</a>
        </div>
      </div>
      {err && <div className="error">{err}</div>}
      <div className="row">
        <section className="card flush wide">
          <table className="t">
            <thead><tr><th>Date</th><th>Salle de réunion</th><th>Durée</th><th>Présents</th><th>Enregistrement</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={5} className="muted">Aucune réunion sur cette période.</td></tr>}
              {rows.map((r) => (
                <tr key={r.id} className={`click ${sel === r.id ? 'sel' : ''}`} onClick={() => setSel(r.id)}>
                  <td>{fmt.short(r.debut)}</td>
                  <td style={{ fontWeight: 600 }}>{r.salon}{r.en_cours && <span className="badge live" style={{ marginLeft: 8 }}>En cours</span>}</td>
                  <td>{fmt.duree(r.duree_min)}</td>
                  <td>{r.presents}</td>
                  <td onClick={(e) => e.stopPropagation()}>{r.enregistrements.length ? r.enregistrements.map((x) => <RecordingLine key={x.id} r={x} compact />) : <span className="muted small">Non enregistré</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        {detail && (
          <aside className="card">
            <div><span className="small muted">{fmt.short(detail.debut)} – {detail.fin ? fmt.time(detail.fin) : 'en cours'}</span><h2 style={{ marginTop: 4 }}>{detail.salon}</h2></div>
            <span className="small muted">Organisé par {detail.organisateur}</span>
            {detail.enregistrements.map((x) => <RecordingLine key={x.id} r={x} />)}
            <b className="small">Présence</b>
            {detail.presences.length === 0 && <span className="muted small">Aucune présence enregistrée.</span>}
            {detail.presences.map((p, i) => (
              <div key={i} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, paddingBottom: 10, borderBottom: '1px solid #EFEDE7' }}>
                <span><b style={{ fontWeight: 500 }}>{p.nom}{p.invite ? ' (invité)' : ''}</b><span className="sub small muted" style={{ display: 'block' }}>{fmt.time(p.arrivee)} – {p.depart ? fmt.time(p.depart) : 'présent'}</span></span>
                <b className="small">{fmt.duree(p.duree_min)}</b>
              </div>
            ))}
          </aside>
        )}
      </div>
    </>
  );
}
