import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api, fmt } from '../api.js';
import { useAuth } from '../auth.jsx';
import { useConfirm } from '../components/Dialog.jsx';
import { chargerCatalogue, FLOUS } from '../effets.js';

const JOURS = [['1', 'Lun.'], ['2', 'Mar.'], ['3', 'Mer.'], ['4', 'Jeu.'], ['5', 'Ven.'], ['6', 'Sam.'], ['0', 'Dim.']];
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

function demain() {
  const d = new Date(Date.now() + 86400000);
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

// Sessions régulières : à partir d'une date, les jours cochés, à l'heure donnée
export function calendrier({ date, heure, jours, nombre }) {
  const out = [];
  if (!date || !heure || !jours.length || nombre < 1) return out;
  const [h, m] = heure.split(':').map(Number);
  const d = new Date(`${date}T00:00:00`);
  for (let i = 0; out.length < nombre && i < 366 * 2; i += 1) {
    if (jours.includes(String(d.getDay()))) {
      const s = new Date(d); s.setHours(h, m, 0, 0);
      out.push(s.toISOString());
    }
    d.setDate(d.getDate() + 1);
  }
  return out;
}

export function ChoixArrierePlan({ value, onChange }) {
  const [cat, setCat] = useState(null);
  useEffect(() => { chargerCatalogue().then(setCat); }, []);
  return (
    <label className="field">Arrière-plan proposé à l’arrivée
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Aucun</option>
        {FLOUS.map((f) => <option key={f.valeur} value={f.valeur}>{f.nom}</option>)}
        {(cat?.images || []).map((i) => <option key={i.valeur} value={i.valeur}>{i.nom}</option>)}
      </select>
      <span className="help">Appliqué à l’arrivée ; chacun peut le changer ou le retirer. Un navigateur qui ne gère pas les effets entre sans effet.</span>
    </label>
  );
}

export default function ClasseForm() {
  const { id } = useParams();
  const editing = Boolean(id);
  const { user } = useAuth();
  const nav = useNavigate();
  const confirm = useConfirm();
  const [c, setC] = useState({ nom: '', description: '', seuil_presence: 75, enregistrement_auto: true, arriere_plan: '', formateurs: [] });
  const [annuaire, setAnnuaire] = useState([]);
  const [apprenants, setApprenants] = useState([]);
  const [ajout, setAjout] = useState('');
  const [rythme, setRythme] = useState({ date: demain(), heure: '09:00', duree: 180, jours: ['2', '4'], nombre: 10 });
  const [titres, setTitres] = useState({});
  const [retirees, setRetirees] = useState([]);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get('/api/annuaire').then(setAnnuaire).catch(() => {});
    if (editing) {
      api.get(`/api/classes/${id}`).then((d) => setC({
        nom: d.nom, description: d.description, seuil_presence: d.seuil_presence, enregistrement_auto: d.enregistrement_auto,
        arriere_plan: d.arriere_plan, formateurs: d.formateurs.filter((f) => !f.createur).map((f) => f.id),
      })).catch((e) => setErr(e.message));
    }
  }, [id, editing]);

  const set = (k, v) => setC((x) => ({ ...x, [k]: v }));
  const seances = useMemo(() => calendrier(rythme).filter((d) => !retirees.includes(d)), [rythme, retirees]);
  const formateursPossibles = annuaire.filter((u) => ['organisateur', 'formateur', 'admin'].includes(u.role) && u.id !== user.id);

  const addApprenant = () => {
    const lignes = ajout.split(/[\n,;]+/).map((x) => x.trim()).filter(Boolean);
    const nouveaux = [];
    for (const v of lignes) {
      const membre = annuaire.find((u) => u.email === v.toLowerCase() || u.nom.toLowerCase() === v.toLowerCase());
      const email = membre ? membre.email : v.toLowerCase();
      if (!EMAIL.test(email)) { setErr(`Adresse e-mail invalide : ${v}`); return; }
      if (![...apprenants, ...nouveaux].some((a) => a.email === email)) nouveaux.push({ email, nom: membre?.nom || '' });
    }
    setApprenants((a) => [...a, ...nouveaux]); setAjout(''); setErr('');
  };

  const submit = async (e) => {
    e.preventDefault();
    const body = { ...c, seuil_presence: Number(c.seuil_presence) };
    if (!editing) {
      const n = apprenants.length;
      const ok = await confirm({
        titre: `Créer la classe « ${c.nom || 'sans nom'} » ?`,
        message: `${seances.length} session${seances.length > 1 ? 's' : ''} programmée${seances.length > 1 ? 's' : ''}. ${n ? `${n} apprenant${n > 1 ? 's' : ''} recevr${n > 1 ? 'ont' : 'a'} un e-mail avec ${n > 1 ? 'leur' : 'son'} lien.` : 'Vous pourrez inscrire les apprenants ensuite.'}`,
        confirmer: 'Créer la classe',
      });
      if (!ok) return;
      body.apprenants = apprenants;
      body.seances = seances.map((d) => ({ debut: d, duree_min: Number(rythme.duree), titre: titres[d] || '' }));
    }
    setBusy(true); setErr('');
    try {
      const r = editing ? await api.patch(`/api/classes/${id}`, body) : await api.post('/api/classes', body);
      nav(`/classes/${r.id}`);
    } catch (ex) { setErr(ex.message); } finally { setBusy(false); }
  };

  return (
    <div className="page" style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      <div>
        <Link to={editing ? `/classes/${id}` : '/classes'} className="small" style={{ fontWeight: 600, textDecoration: 'none' }}>← {editing ? 'La classe' : 'Mes classes'}</Link>
        <h1 style={{ marginTop: 6 }}>{editing ? 'Modifier la classe' : 'Nouvelle classe'}</h1>
      </div>
      {err && <div className="error" role="alert">{err}</div>}
      <form onSubmit={submit} className="row">
        <div className="wide" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
          <section className="card">
            <h2>La classe</h2>
            <label className="field">Nom de la classe
              <input value={c.nom} onChange={(e) => set('nom', e.target.value)} required minLength={2} maxLength={160} placeholder="Kubernetes — administration, promotion de mars" />
            </label>
            <label className="field">Description
              <textarea rows={3} value={c.description} onChange={(e) => set('description', e.target.value)} />
            </label>
            <div className="grid2">
              <label className="field">Présent à partir de (% de la session)
                <input type="number" min={10} max={100} value={c.seuil_presence} onChange={(e) => set('seuil_presence', e.target.value)} />
              </label>
              <ChoixArrierePlan value={c.arriere_plan} onChange={(v) => set('arriere_plan', v)} />
            </div>
            <label className="switch-row" style={{ borderTop: '1px solid #EFEDE7' }}>
              <span><b>Enregistrer chaque session</b><span className="help">Les apprenants inscrits téléchargent la rediffusion pendant 7 jours, puis elle est supprimée. Un bandeau l’indique à tous pendant la session.</span></span>
              <input type="checkbox" role="switch" checked={c.enregistrement_auto} onChange={(e) => set('enregistrement_auto', e.target.checked)} />
            </label>
          </section>

          {!editing && (
            <section className="card">
              <h2>Sessions</h2>
              <div className="grid3">
                <label className="field">À partir du<input type="date" value={rythme.date} onChange={(e) => setRythme({ ...rythme, date: e.target.value })} required /></label>
                <label className="field">Heure<input type="time" value={rythme.heure} onChange={(e) => setRythme({ ...rythme, heure: e.target.value })} required /></label>
                <label className="field">Durée (minutes)<input type="number" min={15} max={1440} value={rythme.duree} onChange={(e) => setRythme({ ...rythme, duree: e.target.value })} /></label>
              </div>
              <div className="grid2">
                <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
                  <legend style={{ marginBottom: 6 }}>Jours</legend>
                  <div className="chips">
                    {JOURS.map(([v, l]) => {
                      const on = rythme.jours.includes(v);
                      return <button key={v} type="button" className={`chip ${on ? 'on' : ''}`} aria-pressed={on}
                        onClick={() => setRythme({ ...rythme, jours: on ? rythme.jours.filter((x) => x !== v) : [...rythme.jours, v] })}>{l}</button>;
                    })}
                  </div>
                </fieldset>
                <label className="field">Nombre de sessions<input type="number" min={0} max={200} value={rythme.nombre} onChange={(e) => setRythme({ ...rythme, nombre: Number(e.target.value) })} /></label>
              </div>
              {seances.length > 0 && (
                <ol className="liste-seances">
                  {seances.map((d, i) => (
                    <li key={d}>
                      <span className="num">{i + 1}</span>
                      <span className="quand">{fmt.jourHeure(d, Number(rythme.duree))}</span>
                      <input aria-label={`Titre de la session ${i + 1}`} placeholder="Titre (facultatif)" value={titres[d] || ''} onChange={(e) => setTitres({ ...titres, [d]: e.target.value })} />
                      <button type="button" className="btn small" onClick={() => setRetirees([...retirees, d])} aria-label={`Retirer la session ${i + 1}`}>Retirer</button>
                    </li>
                  ))}
                </ol>
              )}
              <p className="help" style={{ margin: 0 }}>Vous pourrez ajouter, déplacer ou annuler des sessions depuis la fiche de la classe.</p>
            </section>
          )}
        </div>

        <div style={{ flex: '1 1 320px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 20 }}>
          <section className="card">
            <h2>Formateurs</h2>
            <p className="small" style={{ margin: 0 }}><b>{editing ? 'Créateur de la classe' : user.nom}</b>{!editing && ' (vous)'}</p>
            {formateursPossibles.length === 0 && <p className="help" style={{ margin: 0 }}>Aucun autre compte formateur. Un administrateur crée les comptes dans Administration › Comptes.</p>}
            {formateursPossibles.map((u) => (
              <label key={u.id} className="switch-row">
                <span><b>{u.nom}</b><span className="help">{u.email}</span></span>
                <input type="checkbox" checked={c.formateurs.includes(u.id)}
                  onChange={(e) => set('formateurs', e.target.checked ? [...c.formateurs, u.id] : c.formateurs.filter((x) => x !== u.id))} />
              </label>
            ))}
          </section>

          {!editing && (
            <section className="card">
              <h2>Apprenants</h2>
              <label className="field">Compte Meet ou adresse e-mail (une ou plusieurs, séparées par des virgules)
                <textarea rows={2} value={ajout} onChange={(e) => setAjout(e.target.value)} placeholder="prenom.nom@client.example" />
              </label>
              <button type="button" className="btn" style={{ alignSelf: 'flex-start' }} onClick={addApprenant}>Ajouter</button>
              <ul className="liste-simple">
                {apprenants.map((a) => {
                  const compte = annuaire.some((u) => u.email === a.email);
                  return (
                    <li key={a.email}>
                      <span><b>{a.nom || a.email}</b><span className="muted small" style={{ display: 'block' }}>{compte ? 'Compte Meet' : 'Externe · lien personnel'}</span></span>
                      <button type="button" className="btn small" onClick={() => setApprenants(apprenants.filter((x) => x.email !== a.email))}>Retirer</button>
                    </li>
                  );
                })}
              </ul>
              <p className="help" style={{ margin: 0 }}>Un externe reçoit un lien personnel : pas de code ni de salle d’attente, et sa présence est comptée à son nom.</p>
            </section>
          )}
          <button className="btn primary grand" disabled={busy || c.nom.trim().length < 2}>{editing ? 'Enregistrer' : 'Créer la classe'}</button>
        </div>
      </form>
    </div>
  );
}
