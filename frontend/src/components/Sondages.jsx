// Sondages : formulaire d'une question, barres de résultats, panneau pendant la session, carte de la classe.
import { useDataChannel } from '@livekit/components-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, fmt } from '../api.js';
import { useConfirm } from './Dialog.jsx';

const TYPES = [['unique', 'Choix unique'], ['multiple', 'Choix multiples'], ['texte', 'Réponse courte']];
const DUREES = [['', 'Sans limite'], ['30', '30 secondes'], ['60', '1 minute'], ['120', '2 minutes'], ['300', '5 minutes']];
const enc = new TextEncoder();

// Appels pendant la session : le jeton de réunion identifie le participant
async function appel(token, methode, chemin, corps) {
  const res = await fetch(`/api/meeting-sondages${chemin}`, {
    method: methode,
    headers: { Authorization: `Bearer ${token}`, ...(corps !== undefined ? { 'Content-Type': 'application/json' } : {}) },
    body: corps !== undefined ? JSON.stringify(corps) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Action impossible.');
  return data;
}

export function FormSondage({ onEnvoyer, boutons, initial }) {
  const [q, setQ] = useState(initial?.question || '');
  const [type, setType] = useState(initial?.type || 'unique');
  const [options, setOptions] = useState((initial?.options || ['', '']).join('\n'));
  const [anonyme, setAnonyme] = useState(Boolean(initial?.anonyme));
  const [duree, setDuree] = useState(initial?.duree_s ? String(initial.duree_s) : '');
  const [err, setErr] = useState('');
  const envoyer = async (action) => {
    setErr('');
    try {
      await onEnvoyer({ question: q.trim(), type, options: type === 'texte' ? [] : options.split('\n').map((x) => x.trim()).filter(Boolean),
        anonyme, duree_s: duree ? Number(duree) : null }, action);
      setQ(''); setOptions('\n');
    } catch (e) { setErr(e.message); }
  };
  return (
    <div className="sondage-form">
      {err && <div className="error small" role="alert">{err}</div>}
      <label className="field">Question<input value={q} maxLength={300} onChange={(e) => setQ(e.target.value)} placeholder="Votre question" /></label>
      <label className="field">Type
        <select value={type} onChange={(e) => setType(e.target.value)}>{TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      </label>
      {type !== 'texte' && (
        <label className="field">Choix (un par ligne, 12 au plus)
          <textarea rows={4} value={options} onChange={(e) => setOptions(e.target.value)} placeholder={'Oui\nNon'} />
        </label>
      )}
      <label className="field">Compte à rebours
        <select value={duree} onChange={(e) => setDuree(e.target.value)}>{DUREES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      </label>
      <label className="case-option small"><input type="checkbox" checked={anonyme} onChange={(e) => setAnonyme(e.target.checked)} /> Réponses anonymes (noms ni affichés ni exportés)</label>
      <span className="acts">{boutons.map(([action, libelle, primaire]) => (
        <button key={action} type="button" className={`btn small ${primaire ? 'primary' : ''}`} disabled={q.trim().length < 2} onClick={() => envoyer(action)}>{libelle}</button>
      ))}</span>
    </div>
  );
}

export function Barres({ s }) {
  const r = s.resultats;
  if (!r) return null;
  if (s.type === 'texte') {
    return (
      <ul className="sondage-textes">
        {r.textes.length === 0 && <li className="muted small">Aucune réponse pour l’instant.</li>}
        {r.textes.map((t, i) => <li key={i}>{t.texte}{t.nom ? <span className="muted small"> · {t.nom}</span> : null}</li>)}
      </ul>
    );
  }
  return (
    <ul className="sondage-barres">
      {s.options.map((o, i) => {
        const n = r.compte[i] || 0;
        const pc = r.total ? Math.round((100 * n) / r.total) : 0;
        return (
          <li key={i}>
            <span className="sondage-libelle">{o}</span>
            <span className="sondage-barre" aria-hidden="true"><i style={{ width: `${pc}%` }} /></span>
            <span className="sondage-pc">{pc} % <span className="muted">({n})</span></span>
          </li>
        );
      })}
    </ul>
  );
}

function Rebours({ s }) {
  const [reste, setReste] = useState(s.reste_s);
  useEffect(() => {
    setReste(s.reste_s);
    if (s.reste_s == null) return undefined;
    const t = setInterval(() => setReste((x) => (x > 0 ? x - 1 : 0)), 1000);
    return () => clearInterval(t);
  }, [s.id, s.reste_s]);
  if (reste == null || s.etat !== 'ouvert') return null;
  return <span className={`badge ${reste <= 10 ? 'presence-absent' : 'prog'}`}>{Math.floor(reste / 60)}:{String(reste % 60).padStart(2, '0')}</span>;
}

// État des sondages pendant la session (sondage à intervalles, et tout de suite sur un signal de l'animateur)
export function useSondagesReunion(token, onNouveau) {
  const [data, setData] = useState(null);
  const vu = useRef(null);
  const charger = useCallback(() => appel(token, 'GET', '').then((d) => {
    setData(d);
    const id = d.actif?.etat === 'ouvert' ? d.actif.id : null;
    if (id && id !== vu.current && !d.anime) onNouveau?.();
    vu.current = id;
  }).catch(() => {}), [token, onNouveau]);
  const { send } = useDataChannel('meet-sondage', () => charger());
  useEffect(() => {
    charger();
    const t = setInterval(charger, 4000);
    return () => clearInterval(t);
  }, [charger]);
  const signaler = useCallback(() => send(enc.encode('{"t":"maj"}'), { reliable: true }).catch(() => {}), [send]);
  return { data, charger, signaler, appel: (m, c, b) => appel(token, m, c, b) };
}

function Repondre({ s, sondages }) {
  const [choix, setChoix] = useState(s.ma_reponse?.choix || []);
  const [texte, setTexte] = useState(s.ma_reponse?.texte || '');
  const [err, setErr] = useState('');
  const [ok, setOk] = useState(Boolean(s.ma_reponse));
  useEffect(() => { setChoix(s.ma_reponse?.choix || []); setTexte(s.ma_reponse?.texte || ''); setOk(Boolean(s.ma_reponse)); }, [s.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const basculer = (i) => setChoix((c) => (s.type === 'unique' ? [i] : c.includes(i) ? c.filter((x) => x !== i) : [...c, i]));
  const envoyer = async (e) => {
    e.preventDefault(); setErr('');
    try { await sondages.appel('PUT', `/${s.id}/reponse`, { choix, texte }); setOk(true); sondages.charger(); } catch (x) { setErr(x.message); }
  };
  return (
    <form className="sondage-repondre" onSubmit={envoyer}>
      {s.type === 'texte'
        ? <textarea rows={3} maxLength={1000} aria-label="Votre réponse" value={texte} onChange={(e) => { setTexte(e.target.value); setOk(false); }} />
        : s.options.map((o, i) => (
          <label key={i} className="case-option">
            <input type={s.type === 'unique' ? 'radio' : 'checkbox'} name={`sondage-${s.id}`} checked={choix.includes(i)} onChange={() => { basculer(i); setOk(false); }} /> {o}
          </label>
        ))}
      {err && <span className="small" style={{ color: '#FF8A80' }}>{err}</span>}
      <button className="btn small primary" disabled={ok}>{ok ? 'Réponse enregistrée' : s.ma_reponse ? 'Modifier ma réponse' : 'Envoyer ma réponse'}</button>
      <span className="muted small">{s.anonyme ? 'Réponses anonymes.' : 'Votre nom est visible par le formateur.'} Vous pouvez changer d’avis tant que la question est ouverte.</span>
    </form>
  );
}

// Onglet « Sondages » du panneau de la session
export function PanneauSondages({ sondages }) {
  const confirm = useConfirm();
  const [err, setErr] = useState('');
  const [nouveau, setNouveau] = useState(false);
  const d = sondages.data;
  if (!d) return <div className="panneau-liste" role="tabpanel"><p className="muted small">Chargement…</p></div>;
  const a = d.actif;
  const agir = async (s, action, corps) => {
    setErr('');
    try { await sondages.appel('POST', `/${s.id}/${action}`, corps); sondages.signaler(); sondages.charger(); } catch (e) { setErr(e.message); }
  };
  const creer = async (corps, action) => {
    await sondages.appel('POST', action === 'lancer' ? '?lancer=true' : '', corps);
    sondages.signaler(); sondages.charger(); setNouveau(false);
  };
  return (
    <div className="panneau-liste sondages" role="tabpanel" aria-label="Sondages">
      {err && <p className="small" style={{ color: '#FF8A80' }}>{err}</p>}
      {a ? (
        <div className="sondage-carte">
          <div className="sondage-tete"><b>{a.question}</b><Rebours s={a} /></div>
          <span className="muted small">{a.etat === 'ouvert' ? 'Question ouverte' : 'Question fermée'} · {a.nb_reponses} réponse{a.nb_reponses > 1 ? 's' : ''}{a.anonyme ? ' · anonyme' : ''}</span>
          {!d.anime && a.etat === 'ouvert' && <Repondre s={a} sondages={sondages} />}
          {(d.anime || a.montrer) && <Barres s={a} />}
          {d.anime && (
            <span className="acts">
              {a.etat === 'ouvert' && <button className="btn small" onClick={() => agir(a, 'fermer')}>Fermer la question</button>}
              <button className="btn small" onClick={() => agir(a, 'montrer', { montrer: !a.montrer })}>{a.montrer ? 'Masquer les résultats' : 'Montrer les résultats à tous'}</button>
            </span>
          )}
        </div>
      ) : <p className="muted small">Aucun sondage en cours.</p>}

      {d.anime && <>
        {nouveau
          ? <FormSondage onEnvoyer={creer} boutons={[['lancer', 'Lancer maintenant', true], ['garder', 'Garder pour plus tard']]} />
          : <button className="btn small primary" onClick={() => setNouveau(true)}>Nouvelle question</button>}
        {d.brouillons.length > 0 && <>
          <h3 className="sondage-titre">Préparés</h3>
          {d.brouillons.map((s) => (
            <div key={s.id} className="sondage-ligne"><span>{s.question}</span>
              <button className="btn small" onClick={async () => { if (!a || a.etat !== 'ouvert' || await confirm({ titre: 'Lancer cette question ?', message: 'La question ouverte en ce moment se ferme.', confirmer: 'Lancer' })) agir(s, 'lancer'); }}>Lancer</button></div>
          ))}
        </>}
        {d.poses.filter((s) => s.id !== a?.id).length > 0 && <>
          <h3 className="sondage-titre">Déjà posés dans cette session</h3>
          {d.poses.filter((s) => s.id !== a?.id).map((s) => (
            <div key={s.id} className="sondage-ligne"><span>{s.question} <span className="muted small">· {s.nb_reponses} rép.</span></span>
              <span className="acts">
                <button className="btn small" onClick={() => agir(s, 'montrer', { montrer: true })}>Montrer</button>
                <button className="btn small" onClick={() => agir(s, 'lancer')}>Relancer</button>
              </span></div>
          ))}
        </>}
      </>}
    </div>
  );
}

// Carte « Sondages » de la fiche de la classe (formateurs)
export function SondagesClasse({ c, flash }) {
  const confirm = useConfirm();
  const [d, setD] = useState(null);
  const [form, setForm] = useState(false);
  const [tout, setTout] = useState(false);
  const charger = useCallback(() => api.get(`/api/classes/${c.id}/sondages`).then(setD).catch((e) => flash(e.message, true)), [c.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { charger(); }, [charger]);
  const preparer = async (corps) => { await api.post(`/api/classes/${c.id}/sondages`, corps); setForm(false); charger(); };
  const supprimer = async (s) => {
    if (!(await confirm({ titre: 'Supprimer ce sondage ?', message: s.nb_reponses ? 'Ses réponses sont supprimées aussi.' : 'Il ne sera plus proposé pendant les sessions.', confirmer: 'Supprimer', danger: true }))) return;
    try { await api.del(`/api/classes/${c.id}/sondages/${s.id}`); charger(); } catch (e) { flash(e.message, true); }
  };
  if (!d) return null;
  const poses = tout ? d.poses : d.poses.slice(0, 4);
  return (
    <section className="card">
      <div className="card-head"><h2>Sondages</h2>
        <span className="acts">
          {d.poses.length > 0 && <a className="btn small" href={`/api/classes/${c.id}/sondages.xlsx`} download>Exporter</a>}
          {!form && <button className="btn small" onClick={() => setForm(true)}>Préparer</button>}
        </span></div>
      {form && <FormSondage onEnvoyer={preparer} boutons={[['garder', 'Enregistrer', true]]} />}
      {form && <button className="lien-btn" onClick={() => setForm(false)}>Annuler</button>}
      {d.brouillons.length > 0 && (
        <ul className="liste-simple">
          {d.brouillons.map((s) => <li key={s.id}><span>{s.question}<span className="muted small" style={{ display: 'block' }}>prêt à lancer pendant une session</span></span>
            <button className="btn small" onClick={() => supprimer(s)}>Supprimer</button></li>)}
        </ul>
      )}
      {d.poses.length === 0 && !d.brouillons.length && !form && <p className="muted small" style={{ margin: 0 }}>Préparez des questions à lancer pendant les sessions (onglet Sondages de la session), ou créez-les sur le moment.</p>}
      {poses.map((s) => (
        <div key={s.id} className="sondage-resultat">
          <b>{s.question}</b>
          <span className="muted small">{s.session ? `Session ${s.session.numero}` : ''}{s.ouvert_le ? ` · ${fmt.short(s.ouvert_le)}` : ''} · {s.nb_reponses} réponse{s.nb_reponses > 1 ? 's' : ''}{s.anonyme ? ' · anonyme' : ''}</span>
          <Barres s={s} />
        </div>
      ))}
      {d.poses.length > poses.length && <button className="lien-btn" onClick={() => setTout(true)}>Voir les {d.poses.length} sondages</button>}
    </section>
  );
}
