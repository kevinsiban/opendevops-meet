import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api.js';

// Import d'apprenants depuis Excel (.xlsx) ou CSV : fichier, colonnes, vérification, validation.
// Le fichier n'est pas gardé : le serveur lit et vérifie, la validation renvoie les lignes (corrigées ici).

const ETAPES = ['Fichier', 'Colonnes', 'Vérification', 'Validation'];
const FILTRES = [['tous', 'Toutes'], ['ok', 'Prêtes'], ['avertissement', 'À noter'], ['erreur', 'À corriger']];
const RESULTAT = { ok: ['Prête', 'presence-ok'], avertissement: ['À noter', 'prog'], erreur: ['À corriger', 'presence-absent'] };

function Etapes({ n }) {
  return (
    <ol className="etapes">
      {ETAPES.map((e, i) => <li key={e} className={i < n ? 'faite' : i === n ? 'active' : ''}><span>{i < n ? '✓' : i + 1}</span>{e}</li>)}
    </ol>
  );
}

export default function ImportApprenants() {
  const { id } = useParams();
  const nav = useNavigate();
  const input = useRef(null);
  const [classe, setClasse] = useState(null);
  const [fichier, setFichier] = useState(null);
  const [a, setA] = useState(null);          // résultat de l'analyse
  const [lignes, setLignes] = useState([]);
  const [corr, setCorr] = useState(null);
  const [creer, setCreer] = useState(true);
  const [prevenir, setPrevenir] = useState(true);
  const [filtre, setFiltre] = useState('tous');
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [depot, setDepot] = useState(false);
  useEffect(() => { api.get(`/api/classes/${id}`).then(setClasse).catch((e) => setErr(e.message)); }, [id]);

  const analyser = async (f, correspondance) => {
    setErr(''); setBusy(true);
    const form = new FormData();
    form.append('fichier', f);
    form.append('creer_groupes', creer ? 'true' : 'false');
    if (correspondance) form.append('correspondance', JSON.stringify(correspondance));
    try {
      const r = await api.upload(`/api/classes/${id}/import/analyse`, form);
      setA(r); setLignes(r.lignes); setCorr(r.correspondance); setFichier(f); setFiltre('tous');
    } catch (e) { setErr(e.message); if (!correspondance) { setA(null); } }
    setBusy(false);
  };
  const choisir = (f) => { if (f) analyser(f); };
  const reverifier = async (nouvelles, options = {}) => {
    setErr('');
    try {
      const r = await api.post(`/api/classes/${id}/import/verifier`, { lignes: nouvelles, creer_groupes: options.creer ?? creer });
      setA((x) => ({ ...x, ...r })); setLignes(r.lignes);
    } catch (e) { setErr(e.message); }
  };
  const valider = async () => {
    setErr(''); setBusy(true);
    try {
      const r = await api.post(`/api/classes/${id}/import/valider`, { lignes, creer_groupes: creer, prevenir });
      if (r.lots.length) nav(`/envois/${r.lots[0]}`);
      else nav(`/classes/${id}/affectation`);
    } catch (e) { setErr(e.message); }
    setBusy(false);
  };

  const etape = !a ? 0 : 2;
  const res = a?.resume;
  const vues = lignes.filter((l) => filtre === 'tous' || l.statut === filtre);
  const compte = (k) => (k === 'tous' ? lignes.length : lignes.filter((l) => l.statut === k).length);
  const sauver = () => {
    const nouvelles = lignes.map((l) => (l.n === edit.n ? { ...l, ...edit } : l));
    setEdit(null); reverifier(nouvelles);
  };
  return (
    <main className="page" style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 1200 }}>
      <div>
        <Link to={`/classes/${id}/affectation`} className="small" style={{ fontWeight: 600, textDecoration: 'none' }}>← {classe?.nom || 'Affectation aux sessions'}</Link>
        <h1 style={{ marginTop: 6 }}>Importer des apprenants</h1>
        <p className="muted" style={{ margin: '4px 0 0' }}>Depuis un fichier Excel ou CSV : une ligne par apprenant. Le groupe donne ses sessions par défaut ; la colonne Sessions les remplace pour un apprenant.</p>
      </div>
      <Etapes n={etape} />
      {err && <div className="error" role="alert">{err}</div>}

      <section className={`card import-depot ${depot ? 'survol' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDepot(true); }} onDragLeave={() => setDepot(false)}
        onDrop={(e) => { e.preventDefault(); setDepot(false); choisir(e.dataTransfer.files?.[0]); }}>
        <div className="card-head"><h2>Fichier</h2>
          <a className="btn small" href={`/api/classes/${id}/import/modele.xlsx`} download>Télécharger le modèle Excel</a></div>
        <input ref={input} type="file" hidden accept=".xlsx,.csv,.txt,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv"
          onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; choisir(f); }} />
        {fichier ? (
          <p style={{ margin: 0 }}><b>{fichier.name}</b> <span className="muted small">· {lignes.length} ligne{lignes.length > 1 ? 's' : ''}</span>
            {' '}<button className="btn small" disabled={busy} onClick={() => input.current?.click()}>Changer de fichier</button></p>
        ) : (
          <div className="import-zone">
            <p style={{ margin: 0 }}>Déposez un fichier .xlsx ou .csv ici, ou</p>
            <button className="btn primary" disabled={busy} onClick={() => input.current?.click()}>{busy ? 'Lecture…' : 'Choisir un fichier'}</button>
            <p className="muted small" style={{ margin: 0 }}>Colonnes reconnues : Nom, Prénom, E-mail (obligatoire), Organisation, Groupe, Sessions (« 1, 3, 5-8 » ou « toutes »). 5 000 lignes et 5 Mo au plus.</p>
          </div>
        )}
      </section>

      {a && (
        <section className="card">
          <div className="card-head"><h2>Colonnes reconnues</h2><span className="muted small">{a.entetes.length} colonne{a.entetes.length > 1 ? 's' : ''} dans le fichier</span></div>
          <div className="import-corr">
            {a.champs.map((ch) => (
              <label key={ch.cle} className="field">{ch.libelle}{ch.cle === 'email' ? ' (obligatoire)' : ''}
                <select value={corr?.[ch.cle] ?? ''} onChange={(e) => setCorr({ ...corr, [ch.cle]: e.target.value === '' ? null : Number(e.target.value) })}>
                  <option value="">— non importé —</option>
                  {a.entetes.map((h, i) => <option key={i} value={i}>{h}</option>)}
                </select>
              </label>
            ))}
          </div>
          <span className="acts">
            <button className="btn small" disabled={busy} onClick={() => analyser(fichier, corr)}>Appliquer la correspondance</button>
            <label className="case-option small"><input type="checkbox" checked={creer} onChange={(e) => { setCreer(e.target.checked); reverifier(lignes, { creer: e.target.checked }); }} /> Créer les groupes inconnus</label>
          </span>
        </section>
      )}

      {a && (
        <section className="card">
          <div className="card-head"><h2>Vérification des {lignes.length} lignes</h2>
            <div className="onglets-filtre" role="tablist">
              {FILTRES.map(([k, l]) => <button key={k} role="tab" aria-selected={filtre === k} className={`onglet ${filtre === k ? 'actif' : ''}`} onClick={() => setFiltre(k)}>{l} · {compte(k)}</button>)}
            </div>
          </div>
          <div className="import-resume">
            <span><b>{res.nouveaux}</b> nouveau{res.nouveaux > 1 ? 'x' : ''} apprenant{res.nouveaux > 1 ? 's' : ''}{res.comptes ? `, dont ${res.comptes} compte${res.comptes > 1 ? 's' : ''} Meet` : ''}</span>
            <span><b>{res.mis_a_jour}</b> déjà inscrit{res.mis_a_jour > 1 ? 's' : ''} : mis à jour</span>
            <span className={res.erreur ? 'txt-rouge' : ''}><b>{res.erreur}</b> à corriger (ignorée{res.erreur > 1 ? 's' : ''} sinon)</span>
            {res.nouveaux_groupes.length > 0 && <span><b>{res.nouveaux_groupes.length}</b> groupe{res.nouveaux_groupes.length > 1 ? 's' : ''} créé{res.nouveaux_groupes.length > 1 ? 's' : ''} : {res.nouveaux_groupes.join(', ')}</span>}
          </div>
          <div className="table-wrap">
            <table className="t t-pile">
              <thead><tr><th scope="col">Ligne</th><th scope="col">Apprenant</th><th scope="col">Organisation</th><th scope="col">Groupe</th><th scope="col">Sessions</th><th scope="col">Résultat</th><th scope="col"><span className="sr-only">Action</span></th></tr></thead>
              <tbody>
                {vues.map((l) => (edit?.n === l.n ? (
                  <tr key={l.n}><td>{l.n}</td><td colSpan={6} className="pile-suite">
                    <div className="edition-seance">
                      <input aria-label="Nom" value={edit.nom} onChange={(e) => setEdit({ ...edit, nom: e.target.value })} />
                      <input aria-label="E-mail" value={edit.email} onChange={(e) => setEdit({ ...edit, email: e.target.value })} />
                      <input aria-label="Organisation" value={edit.organisation} onChange={(e) => setEdit({ ...edit, organisation: e.target.value })} />
                      <input aria-label="Groupe" style={{ maxWidth: 90 }} value={edit.groupe} onChange={(e) => setEdit({ ...edit, groupe: e.target.value })} />
                      <input aria-label="Sessions" style={{ maxWidth: 120 }} placeholder="1, 3-5" value={edit.sessions} onChange={(e) => setEdit({ ...edit, sessions: e.target.value })} />
                      <button className="btn small primary" onClick={sauver}>Vérifier</button><button className="btn small" onClick={() => setEdit(null)}>Annuler</button>
                    </div>
                  </td></tr>
                ) : (
                  <tr key={l.n} className={l.statut === 'erreur' ? 'ligne-erreur' : ''}>
                    <td>{l.n}</td>
                    <td className="pile-plein"><b>{l.nom || '—'}</b><div className="muted small">{l.email || 'sans adresse'}</div></td>
                    <td data-label="Organisation">{l.organisation || '—'}</td>
                    <td data-label="Groupe">{l.groupe ? <span className="badge">{l.groupe}</span> : '—'}</td>
                    <td data-label="Sessions">{l.sessions || <span className="muted small">du groupe</span>}</td>
                    <td data-label="Résultat"><span className={`badge ${RESULTAT[l.statut][1]}`}>{RESULTAT[l.statut][0]}</span>
                      {l.compte && <span className="badge" style={{ marginLeft: 4 }}>Compte Meet</span>}
                      {l.messages.map((m) => <div key={m} className="muted small">{m}</div>)}</td>
                    <td className="pile-actions"><button className="btn small" onClick={() => setEdit({ n: l.n, nom: l.nom, email: l.email, organisation: l.organisation, groupe: l.groupe, sessions: l.sessions })}>Corriger</button></td>
                  </tr>
                )))}
                {vues.length === 0 && <tr><td colSpan={7} className="muted small">Aucune ligne dans cette catégorie.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {a && (
        <section className="card">
          <h2>Validation</h2>
          {Object.keys(res.attente).length > 0 && (
            <p className="notice" style={{ margin: 0 }}>Sessions complètes : {Object.values(res.attente).reduce((x, y) => x + y, 0)} affectation{Object.values(res.attente).reduce((x, y) => x + y, 0) > 1 ? 's' : ''} en liste d’attente. Le premier en attente prend la place qui se libère.</p>
          )}
          <label className="case-option"><input type="checkbox" checked={prevenir} onChange={(e) => setPrevenir(e.target.checked)} />
            Prévenir par e-mail : inscription aux nouveaux apprenants, sessions mises à jour aux déjà inscrits (par la file d’envoi).</label>
          <span className="acts">
            <Link className="btn" to={`/classes/${id}/affectation`}>Annuler</Link>
            <button className="btn primary" disabled={busy || !res.a_importer} onClick={valider}>
              {busy ? 'Import…' : `Importer ${res.a_importer} apprenant${res.a_importer > 1 ? 's' : ''}`}
            </button>
          </span>
          {res.erreur > 0 && <p className="muted small" style={{ margin: 0 }}>Les {res.erreur} ligne{res.erreur > 1 ? 's' : ''} à corriger ne sont pas importée{res.erreur > 1 ? 's' : ''} : corrigez-les ici, ou plus tard dans la fiche de la classe.</p>}
        </section>
      )}
    </main>
  );
}
