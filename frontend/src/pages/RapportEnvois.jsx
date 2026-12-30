import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api, fmt } from '../api.js';
import { BarreEnvoi } from '../components/Envois.jsx';

// Rapport d'envoi des e-mails d'une classe : chiffres, envois groupés, et e-mails reçus par apprenant.

const ETAT_LOT = { planifie: ['Programmé', 'prog'], en_cours: ['En cours', 'live'], pause: ['En pause', 'prog'], annule: ['Annulé', ''], termine: ['Terminé', 'presence-ok'] };
const ETAT_APPRENANT = {
  recu: ['Reçu', 'presence-ok'], echec: ['Échec', 'presence-absent'], programme: ['Programmé', 'prog'],
  en_file: ['En file', 'live'], jamais: ['Aucun e-mail', ''],
};
const FILTRES = [['tous', 'Tous'], ['echec', 'En échec'], ['jamais', 'Aucun e-mail'], ['programme', 'Programmés']];

export default function RapportEnvois() {
  const { id } = useParams();
  const [r, setR] = useState(null);
  const [err, setErr] = useState('');
  const [q, setQ] = useState('');
  const [filtre, setFiltre] = useState('tous');
  const [tousLots, setTousLots] = useState(false);
  useEffect(() => {
    let fini = false;
    let t;
    const charger = () => api.get(`/api/classes/${id}/rapport-envois`).then((d) => {
      if (fini) return;
      setR(d);
      // tant qu'un envoi est en cours, le rapport se met à jour
      if (d.lots.some((l) => l.etat === 'en_cours')) t = setTimeout(charger, 3000);
    }).catch((e) => setErr(e.message));
    charger();
    return () => { fini = true; clearTimeout(t); };
  }, [id]);
  if (err) return <div className="page"><div className="error">{err}</div></div>;
  if (!r) return <div className="waiting"><div className="spinner" /></div>;
  const s = r.resume;
  const compte = (k) => (k === 'tous' ? r.apprenants.length : r.apprenants.filter((a) => a.etat === k).length);
  const apprenants = r.apprenants.filter((a) => (filtre === 'tous' || a.etat === filtre)
    && (!q || `${a.nom} ${a.email}`.toLowerCase().includes(q.trim().toLowerCase())));
  const lots = tousLots ? r.lots : r.lots.slice(0, 8);
  return (
    <main className="page" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="page-head">
        <div>
          <Link to={`/classes/${id}`} className="small" style={{ fontWeight: 600, textDecoration: 'none' }}>← {r.classe.nom}</Link>
          <h1 style={{ marginTop: 6 }}>Rapport d’envoi des e-mails</h1>
          <p className="muted" style={{ margin: '4px 0 0' }}>Inscriptions, sessions, convocations, rappels et annulations de la classe. « Envoyé » : accepté par le serveur de messagerie.</p>
        </div>
        <div className="page-actions"><a className="btn" href={`/api/classes/${id}/rapport-envois.csv`} download>Exporter CSV</a></div>
      </div>

      <div className="kpis">
        <div className="kpi"><div className="l">E-mails envoyés</div><div className="v">{s.envoyes}</div><div className="s">sur {s.emails} e-mail{s.emails > 1 ? 's' : ''} · {s.lots} envoi{s.lots > 1 ? 's' : ''} groupé{s.lots > 1 ? 's' : ''}</div></div>
        <div className="kpi"><div className="l">Taux de remise</div><div className={`v ${s.taux != null && s.taux >= 95 ? 'txt-vert' : ''}`}>{s.taux == null ? '—' : `${s.taux} %`}</div><div className="s">envoyés / (envoyés + échecs)</div></div>
        <div className="kpi"><div className="l">En échec</div><div className={`v ${s.echecs ? 'txt-rouge' : ''}`}>{s.echecs}</div><div className="s">{s.en_file ? `${s.en_file} en file` : 'aucun en file'}{s.annules ? ` · ${s.annules} annulé${s.annules > 1 ? 's' : ''}` : ''}</div></div>
        <div className="kpi"><div className="l">Programmés</div><div className="v">{s.programmes}</div><div className="s">{s.jamais} apprenant{s.jamais > 1 ? 's' : ''} sans aucun e-mail</div></div>
      </div>

      <section className="card">
        <div className="card-head"><h2>Envois groupés</h2></div>
        {r.lots.length === 0 ? <p className="muted small" style={{ margin: 0 }}>Aucun e-mail envoyé pour cette classe.</p> : (
          <div className="table-wrap">
            <table className="t t-pile">
              <thead><tr><th scope="col">Envoi</th><th scope="col">Date</th><th scope="col">État</th><th scope="col">Progression</th><th scope="col"><span className="sr-only">Action</span></th></tr></thead>
              <tbody>
                {lots.map((l) => {
                  const [lib, cls] = ETAT_LOT[l.etat] || [l.etat, ''];
                  return (
                    <tr key={l.id}>
                      <td className="pile-plein"><b>{l.libelle}</b><div className="muted small">{l.total} e-mail{l.total > 1 ? 's' : ''}{l.priorite === 'urgent' ? ' · prioritaire' : ''}</div></td>
                      <td data-label="Date">{l.etat === 'planifie' ? <>pour {fmt.short(l.planifie_le)}</> : fmt.short(l.cree_le)}</td>
                      <td data-label="État"><span className={`badge ${cls}`}>{lib}</span></td>
                      <td data-label="Progression" className="rapport-prog">
                        <BarreEnvoi lot={l} fine />
                        <span className="small">{l.envoyes} envoyé{l.envoyes > 1 ? 's' : ''}{l.echecs ? ` · ${l.echecs} échec${l.echecs > 1 ? 's' : ''}` : ''}{l.annules ? ` · ${l.annules} annulé${l.annules > 1 ? 's' : ''}` : ''}</span>
                      </td>
                      <td className="pile-actions"><Link className="btn small" to={`/envois/${l.id}`}>Détail</Link></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {r.lots.length > lots.length && <button className="lien-btn" onClick={() => setTousLots(true)}>Voir les {r.lots.length} envois</button>}
      </section>

      <section className="card">
        <div className="card-head pile-tete"><h2>Par apprenant</h2>
          <div className="onglets-filtre" role="tablist" aria-label="Filtrer">
            {FILTRES.map(([k, l]) => <button key={k} role="tab" aria-selected={filtre === k} className={`onglet ${filtre === k ? 'actif' : ''}`} onClick={() => setFiltre(k)}>{l} · {compte(k)}</button>)}
          </div>
        </div>
        <input className="input" type="search" aria-label="Rechercher un apprenant" placeholder="Rechercher un apprenant" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="table-wrap">
          <table className="t t-pile">
            <thead><tr><th scope="col">Apprenant</th><th scope="col">État</th><th scope="col">Reçus</th><th scope="col">Dernier e-mail reçu</th></tr></thead>
            <tbody>
              {apprenants.length === 0 && <tr><td colSpan={4} className="muted small">Aucun apprenant ne correspond.</td></tr>}
              {apprenants.map((a) => {
                const [lib, cls] = ETAT_APPRENANT[a.etat];
                return (
                  <tr key={a.id}>
                    <td className="pile-plein"><b>{a.nom || a.email}</b><div className="muted small">{a.email}</div></td>
                    <td data-label="État"><span className={`badge ${cls}`}>{lib}</span>
                      {a.programme_le && a.etat !== 'programme' && <div className="muted small">programmé pour {fmt.short(a.programme_le)}</div>}
                      {a.etat === 'programme' && <div className="muted small">pour {fmt.short(a.programme_le)}</div>}
                      {a.etat === 'echec' && a.derniere_erreur && <div className="muted small">{a.derniere_erreur}</div>}</td>
                    <td data-label="Reçus">{a.recus}{a.echecs ? <span className="txt-rouge small"> · {a.echecs} échec{a.echecs > 1 ? 's' : ''}</span> : ''}</td>
                    <td data-label="Dernier e-mail reçu">{a.dernier_le ? <><span className="small">{fmt.short(a.dernier_le)}</span><div className="muted small">{a.dernier_sujet}</div></> : <span className="muted small">—</span>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="muted small" style={{ margin: 0 }}>Pour écrire à des apprenants (tout de suite ou à une date précise), sélectionnez-les dans la fiche de la classe, carte Apprenants.</p>
      </section>
    </main>
  );
}
