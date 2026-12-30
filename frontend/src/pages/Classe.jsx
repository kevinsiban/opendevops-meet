import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api, fmt, taille, toLocalInput, fromLocalInput } from '../api.js';
import { useConfirm } from '../components/Dialog.jsx';
import { BandeauEnvois } from '../components/Envois.jsx';
import { SondagesClasse } from '../components/Sondages.jsx';
import { Marque } from '../components/Layout.jsx';

const STATUT = { present: ['Présent', 'presence-ok'], partiel: ['Partiel', 'presence-partiel'], absent: ['Absent', 'presence-absent'] };
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function Presence({ statut }) {
  const [l, c] = STATUT[statut] || ['—', ''];
  return <span className={`badge ${c}`}>{l}</span>;
}

export function Rediffusion({ r, lien }) {
  if (!r) return <span className="muted small">—</span>;
  if (r.etat === 'en_cours') return <span className="badge live">Enregistrement en cours</span>;
  if (r.etat === 'expiree') return <span className="badge">Expirée</span>;
  const j = r.jours_restants;
  const badge = <span className={`badge ${j <= 2 ? 'prog' : 'presence-ok'}`}>Encore {j} jour{j > 1 ? 's' : ''}</span>;
  return lien ? <span className="rediff">{badge}<a className="btn small" href={lien} download>Télécharger</a></span> : badge;
}

const titreSeance = (s) => `Session ${s.numero}${s.titre ? ` · ${s.titre}` : ''}`;

// --- Vue d'un apprenant (compte Meet ou lien personnel) -------------------------------------------

export function VueApprenant({ c, rejoindre }) {
  const p = c.prochaine;
  const passees = c.seances.filter((s) => s.termine);
  return (
    <main className="page classe-page" style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 1100 }}>
      <div>
        {!c.externe && <Link to="/classes" className="small" style={{ fontWeight: 600, textDecoration: 'none' }}>← Mes classes</Link>}
        <h1 style={{ marginTop: 6 }}>{c.nom}</h1>
        <p className="muted" style={{ margin: '4px 0 0' }}>Formateur : {c.formateur}{c.description ? ` · ${c.description}` : ''}</p>
      </div>

      <section className={`card prochaine ${p?.en_cours ? 'live' : ''}`}>
        {p ? (
          <>
            <div>
              <span className="eyebrow">{p.en_cours ? 'Session en cours' : 'Prochaine session'}</span>
              <h2 style={{ margin: '4px 0' }}>{titreSeance(p)}</h2>
              <p style={{ margin: 0 }}>{fmt.date(p.debut)} · {fmt.duree(p.duree_min)}</p>
            </div>
            <div className="prochaine-action">
              <button className="btn primary grand" disabled={!p.en_cours} onClick={() => rejoindre(p)}>Rejoindre la session</button>
              {!p.en_cours && <span className="muted small">Le bouton s’active quand le formateur démarre la session.</span>}
            </div>
          </>
        ) : <p style={{ margin: 0 }}>Aucune session à venir.</p>}
        {c.seances.some((s) => s.attente && !s.termine) && (
          <p className="muted small" style={{ margin: 0, flexBasis: '100%' }}>
            Liste d’attente : {c.seances.filter((s) => s.attente && !s.termine).map((s) => `session ${s.numero} (${fmt.short(s.debut)})`).join(', ')}. Vous serez prévenu(e) par e-mail si une place se libère.
          </p>
        )}
      </section>

      <div className="row">
        <section className="card" style={{ flex: '2 1 480px' }}>
          <h2>Rediffusions</h2>
          <p className="muted small" style={{ margin: 0 }}>Chaque session enregistrée se télécharge pendant {c.conservation_jours} jours, puis elle est supprimée du serveur.</p>
          {passees.length === 0 && <p className="muted small">Aucune session terminée pour l’instant.</p>}
          <ul className="liste-simple">
            {[...passees].reverse().map((s) => (
              <li key={s.id} className={s.rediffusion?.etat === 'expiree' ? 'grise' : ''}>
                <span><b>{titreSeance(s)}</b><span className="muted small" style={{ display: 'block' }}>
                  {fmt.date(s.debut)}{s.rediffusion?.duree_min ? ` · ${fmt.duree(s.rediffusion.duree_min)}` : ''}{s.rediffusion?.taille ? ` · ${taille(s.rediffusion.taille)}` : ''}
                </span></span>
                <Rediffusion r={s.rediffusion} lien={s.rediffusion?.lien} />
              </li>
            ))}
          </ul>
        </section>
        <div style={{ flex: '1 1 320px', display: 'flex', flexDirection: 'column', gap: 20, minWidth: 0 }}>
          <section className="card">
            <h2>Mon assiduité</h2>
            {c.assiduite?.terminees ? (
              <>
                <p style={{ margin: 0 }}><b style={{ fontSize: 28 }}>{c.assiduite.suivies} / {c.assiduite.terminees}</b> <span className="muted small">sessions suivies</span></p>
                <ul className="liste-simple">
                  {passees.map((s) => <li key={s.id}><span>Session {s.numero}</span><Presence statut={s.ma_presence} /></li>)}
                </ul>
              </>
            ) : <p className="muted small" style={{ margin: 0 }}>Aucune session terminée pour l’instant.</p>}
          </section>
          <section className="card">
            <h2>Supports de cours</h2>
            {c.supports.length === 0 && <p className="muted small" style={{ margin: 0 }}>Aucun support pour l’instant.</p>}
            <ul className="liste-simple">
              {c.supports.map((s) => <li key={s.id}><span>{s.nom} <span className="muted small">· {taille(s.taille)}</span></span><a href={s.lien} download>Télécharger</a></li>)}
            </ul>
          </section>
        </div>
      </div>
      <p className="muted small" style={{ margin: 0 }}>
        {c.enregistrement_auto ? 'Les sessions sont enregistrées : un bandeau l’indique pendant le cours. ' : ''}
        {c.externe ? 'Votre lien est personnel : il sert à compter votre présence, ne le partagez pas.' : ''}
      </p>
    </main>
  );
}

// --- Fiche du formateur ---------------------------------------------------------------------------

function useFlash() {
  const [msg, setMsg] = useState(null);
  const t = useRef(null);
  const flash = (texte, erreur = false) => { setMsg({ texte, erreur }); clearTimeout(t.current); t.current = setTimeout(() => setMsg(null), 4000); };
  return [msg, flash];
}

function Seances({ c, setC, flash }) {
  const confirm = useConfirm();
  const nav = useNavigate();
  const [edit, setEdit] = useState(null);
  const [ajout, setAjout] = useState(null);
  const [tout, setTout] = useState(false);
  const prochaine = c.prochaine?.id;
  const groupes = c.affectation || c.groupes.length > 0;
  const nomGroupe = (gid) => c.groupes.find((g) => g.id === gid)?.nom;
  const liste = tout ? c.seances : c.seances.filter((s, i) => i < 6 || s.id === prochaine);
  const enregistrer = async () => {
    try {
      const extra = groupes ? {
        ...(edit.groupe_id === '' ? { groupe_tous: true } : { groupe_id: Number(edit.groupe_id) }), places: edit.places === '' ? 0 : Number(edit.places),
      } : {};
      setC(await api.patch(`/api/classes/${c.id}/seances/${edit.id}`, { debut: fromLocalInput(edit.debut), duree_min: Number(edit.duree_min), titre: edit.titre, ...extra }));
      setEdit(null); flash('Session modifiée : les apprenants sont prévenus par e-mail si la date ou la durée change.');
    } catch (e) { flash(e.message, true); }
  };
  const annuler = async (s) => {
    if (!(await confirm({ titre: `Annuler la session ${s.numero} ?`, message: 'Les apprenants reçoivent un e-mail d’annulation. Les sessions suivantes sont renumérotées.', confirmer: 'Annuler la session', danger: true }))) return;
    try { setC(await api.del(`/api/classes/${c.id}/seances/${s.id}`)); } catch (e) { flash(e.message, true); }
  };
  const ajouter = async () => {
    try {
      setC(await api.post(`/api/classes/${c.id}/seances`, [{ debut: fromLocalInput(ajout.debut), duree_min: Number(ajout.duree_min), titre: ajout.titre }]));
      setAjout(null);
    } catch (e) { flash(e.message, true); }
  };
  return (
    <section className="card">
      <div className="card-head"><h2>Sessions</h2>
        <button className="btn small" onClick={() => setAjout({ debut: toLocalInput(new Date(Date.now() + 86400000).toISOString()), duree_min: c.seances.at(-1)?.duree_min || 180, titre: '' })}>Ajouter une session</button></div>
      {ajout && (
        <div className="edition-seance">
          <input type="datetime-local" aria-label="Date et heure" value={ajout.debut} onChange={(e) => setAjout({ ...ajout, debut: e.target.value })} />
          <input type="number" aria-label="Durée en minutes" min={15} max={1440} value={ajout.duree_min} onChange={(e) => setAjout({ ...ajout, duree_min: e.target.value })} />
          <input aria-label="Titre" placeholder="Titre (facultatif)" value={ajout.titre} onChange={(e) => setAjout({ ...ajout, titre: e.target.value })} />
          <button className="btn small primary" onClick={ajouter}>Ajouter</button><button className="btn small" onClick={() => setAjout(null)}>Annuler</button>
        </div>
      )}
      {c.seances.length === 0 ? <p className="muted small">Aucune session : ajoutez-en une.</p> : (
        <div className="table-wrap">
          <table className="t t-pile">
            <thead><tr><th scope="col">N°</th><th scope="col">Date</th><th scope="col">Présents</th><th scope="col">Rediffusion</th><th scope="col">Action</th></tr></thead>
            <tbody>
              {liste.map((s) => (edit?.id === s.id ? (
                <tr key={s.id}><td>{s.numero}</td><td colSpan={4} className="pile-suite">
                  <div className="edition-seance">
                    <input type="datetime-local" aria-label="Date et heure" value={edit.debut} onChange={(e) => setEdit({ ...edit, debut: e.target.value })} />
                    <input type="number" aria-label="Durée en minutes" min={15} max={1440} value={edit.duree_min} onChange={(e) => setEdit({ ...edit, duree_min: e.target.value })} />
                    <input aria-label="Titre" value={edit.titre} onChange={(e) => setEdit({ ...edit, titre: e.target.value })} />
                    {groupes && <>
                      <select aria-label="Pour" value={edit.groupe_id} onChange={(e) => setEdit({ ...edit, groupe_id: e.target.value })}>
                        <option value="">Tous les groupes</option>
                        {c.groupes.map((g) => <option key={g.id} value={g.id}>Groupe {g.nom}</option>)}
                      </select>
                      <input type="number" aria-label="Places (vide : sans limite)" placeholder="Places" min={1} max={1000} style={{ maxWidth: 90 }} value={edit.places} onChange={(e) => setEdit({ ...edit, places: e.target.value })} />
                    </>}
                    <button className="btn small primary" onClick={enregistrer}>Enregistrer</button><button className="btn small" onClick={() => setEdit(null)}>Annuler</button>
                  </div>
                </td></tr>
              ) : (
                <tr key={s.id} className={s.id === prochaine ? 'prochaine-ligne' : ''}>
                  <td><b>{s.numero}</b></td>
                  <td><b>{fmt.jourHeure(s.debut)}</b><div className="muted small">{fmt.duree(s.duree_min)}{s.titre ? ` · ${s.titre}` : ''}
                    {!s.termine && s.code_acces ? ` · code ${s.code_acces}` : ''}
                    {groupes ? ` · ${s.groupe_id ? `groupe ${nomGroupe(s.groupe_id)}` : 'tous'} · ${s.affectes}${s.places ? ` / ${s.places} places` : ' affectés'}` : ''}</div></td>
                  <td data-label="Présents">{s.termine ? `${s.presents ?? 0} / ${c.affectation ? s.affectes : c.apprenants.length}` : s.en_cours ? <span className="badge live">En cours</span> : <span className="muted small">à venir</span>}</td>
                  <td data-label="Rediffusion">{s.rediffusion ? <Rediffusion r={s.rediffusion} lien={s.rediffusion.lien} /> : <span className="muted small">{s.enregistrement_auto && !s.termine ? 'enregistrement auto' : '—'}</span>}</td>
                  <td className="pile-actions"><span className="acts">
                    {(s.en_cours || s.id === prochaine) && <button className="btn small primary" onClick={() => nav(`/reunion/${s.id}`)}>{s.en_cours ? 'Rejoindre' : 'Démarrer'}</button>}
                    {!s.termine && !s.en_cours && <button className="btn small" onClick={() => setEdit({ id: s.id, debut: toLocalInput(s.debut), duree_min: s.duree_min, titre: s.titre, groupe_id: s.groupe_id ?? '', places: s.places ?? '' })}>Modifier</button>}
                    {!s.termine && !s.en_cours && s.statut === 'programme' && <button className="btn small" onClick={() => annuler(s)}>Annuler</button>}
                  </span></td>
                </tr>
              )))}
            </tbody>
          </table>
        </div>
      )}
      {c.seances.length > liste.length && <button className="lien-btn" onClick={() => setTout(true)}>Voir les {c.seances.length - liste.length} autres sessions</button>}
    </section>
  );
}

const FILTRES_APPRENANTS = [['tous', 'Tous'], ['non', 'Non prévenus'], ['changes', 'Sessions changées']];

// E-mail aux apprenants choisis : tout de suite ou à une date précise
function EnvoiChoisis({ c, ids, fini, flash }) {
  const [modele, setModele] = useState('inscription');
  const [quand, setQuand] = useState('maintenant');
  const [date, setDate] = useState(() => toLocalInput(new Date(Date.now() + 86400000).toISOString()).slice(0, 11) + '08:00');
  const [busy, setBusy] = useState(false);
  const n = ids.length;
  const envoyer = async () => {
    setBusy(true);
    try {
      const r = await api.post(`/api/classes/${c.id}/apprenants/envoyer`, { apprenant_ids: ids, modele, quand: quand === 'plus-tard' ? fromLocalInput(date) : null });
      flash(r.planifie_le ? `${r.total} e-mail${r.total > 1 ? 's' : ''} programmé${r.total > 1 ? 's' : ''} pour ${fmt.date(r.planifie_le)} : annulable jusqu’au départ.`
        : `${r.total} e-mail${r.total > 1 ? 's' : ''} mis en file d’envoi.`);
      fini(r);
    } catch (e) { flash(e.message, true); }
    setBusy(false);
  };
  return (
    <div className="envoi-choisis" role="group" aria-label="Envoyer un e-mail aux apprenants sélectionnés">
      <b>{n} apprenant{n > 1 ? 's' : ''} sélectionné{n > 1 ? 's' : ''}</b>
      <label className="field">E-mail
        <select value={modele} onChange={(e) => setModele(e.target.value)}>
          <option value="inscription">Inscription : lien personnel et calendrier</option>
          <option value="sessions">Vos sessions : liste détaillée (et liste d’attente)</option>
        </select>
      </label>
      <fieldset className="envoi-quand">
        <legend>Envoi</legend>
        <label className="case-option"><input type="radio" name="quand" checked={quand === 'maintenant'} onChange={() => setQuand('maintenant')} /> Maintenant</label>
        <label className="case-option"><input type="radio" name="quand" checked={quand === 'plus-tard'} onChange={() => setQuand('plus-tard')} /> Le</label>
        <input type="datetime-local" aria-label="Date et heure de l’envoi" value={date} disabled={quand !== 'plus-tard'} onChange={(e) => setDate(e.target.value)} />
      </fieldset>
      <span className="acts">
        <button className="btn small primary" disabled={busy || (quand === 'plus-tard' && !date)} onClick={envoyer}>
          {busy ? 'Envoi…' : quand === 'plus-tard' ? `Programmer ${n} e-mail${n > 1 ? 's' : ''}` : `Envoyer ${n} e-mail${n > 1 ? 's' : ''}`}
        </button>
        <button className="btn small" onClick={() => fini(null)}>Annuler</button>
      </span>
      <span className="muted small">Un envoi programmé part par la file d’envoi à l’heure choisie (heure de votre poste), avec les sessions à jour à ce moment-là.</span>
    </div>
  );
}

function Apprenants({ c, setC, flash, onEnvoi }) {
  const confirm = useConfirm();
  const [ajout, setAjout] = useState('');
  const [tout, setTout] = useState(false);
  const [q, setQ] = useState('');
  const [filtre, setFiltre] = useState('tous');
  const [sel, setSel] = useState(() => new Set());
  const [envoi, setEnvoi] = useState(false);
  const filtres = c.apprenants.filter((a) => (filtre === 'tous' || (filtre === 'non' ? !a.notifie : a.a_prevenir))
    && (!q || `${a.nom} ${a.email} ${a.organisation || ''}`.toLowerCase().includes(q.trim().toLowerCase())));
  const cherche = q || filtre !== 'tous';
  const liste = tout || cherche ? filtres : filtres.slice(0, 8);
  const choisis = [...sel].filter((id) => c.apprenants.some((a) => a.id === id));
  const tousCoches = filtres.length > 0 && filtres.every((a) => sel.has(a.id));
  const basculer = (id) => setSel((x) => { const y = new Set(x); if (y.has(id)) y.delete(id); else y.add(id); return y; });
  const toutCocher = () => setSel((x) => { const y = new Set(x); filtres.forEach((a) => (tousCoches ? y.delete(a.id) : y.add(a.id))); return y; });
  const compte = (k) => (k === 'tous' ? c.apprenants.length : c.apprenants.filter((a) => (k === 'non' ? !a.notifie : a.a_prevenir)).length);
  const ajouter = async () => {
    const items = ajout.split(/[\n,;]+/).map((x) => x.trim()).filter(Boolean);
    const bad = items.find((x) => !EMAIL.test(x));
    if (bad) { flash(`Adresse e-mail invalide : ${bad}`, true); return; }
    if (!items.length) return;
    try { setC(await api.post(`/api/classes/${c.id}/apprenants`, items.map((email) => ({ email })))); setAjout(''); flash('Inscription mise en file d’envoi : la progression s’affiche en haut de la page.'); } catch (e) { flash(e.message, true); }
  };
  const copier = async (a) => { await navigator.clipboard.writeText(a.lien); flash(`Lien de ${a.nom || a.email} copié.`); };
  const renvoyer = async (a) => {
    if (!(await confirm({ titre: `Renvoyer le lien à ${a.nom || a.email} ?`, message: 'L’apprenant reçoit de nouveau l’e-mail d’inscription avec son lien.', confirmer: 'Renvoyer' }))) return;
    try { await api.post(`/api/classes/${c.id}/apprenants/${a.id}/renvoyer`); flash('E-mail mis en file d’envoi.'); } catch (e) { flash(e.message, true); }
  };
  const retirer = async (a) => {
    if (!(await confirm({ titre: `Retirer ${a.nom || a.email} de la classe ?`, message: a.compte ? 'La classe disparaît de son espace.' : 'Son lien personnel cesse aussitôt de fonctionner.', confirmer: 'Retirer', danger: true }))) return;
    try { setC(await api.del(`/api/classes/${c.id}/apprenants/${a.id}`)); } catch (e) { flash(e.message, true); }
  };
  return (
    <section className="card">
      <div className="card-head pile-tete"><h2>Apprenants</h2>
        <span className="acts">
          <Link className="btn small" to={`/classes/${c.id}/import`}>Importer (Excel)</Link>
          <Link className="btn small" to={`/classes/${c.id}/affectation`}>Affectation aux sessions</Link>
        </span></div>
      <div className="af-barre">
        <input className="input" type="search" aria-label="Rechercher un apprenant" placeholder="Rechercher un apprenant (nom, e-mail, organisation)" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="onglets-filtre" role="tablist" aria-label="Filtrer les apprenants">
          {FILTRES_APPRENANTS.filter(([k]) => k !== 'changes' || c.affectation).map(([k, l]) => (
            <button key={k} role="tab" aria-selected={filtre === k} className={`onglet ${filtre === k ? 'actif' : ''}`} onClick={() => setFiltre(k)}>{l} · {compte(k)}</button>
          ))}
        </div>
      </div>
      {filtres.length > 0 && (
        <label className="case-option small tout-cocher">
          <input type="checkbox" checked={tousCoches} onChange={toutCocher} />
          {tousCoches ? 'Tout désélectionner' : `Sélectionner les ${filtres.length} apprenant${filtres.length > 1 ? 's' : ''} affiché${filtres.length > 1 ? 's' : ''}`}
        </label>
      )}
      {choisis.length > 0 && !envoi && (
        <div className="selection-barre" role="status">
          <span><b>{choisis.length}</b> sélectionné{choisis.length > 1 ? 's' : ''}</span>
          <button className="btn small primary" onClick={() => setEnvoi(true)}>Envoyer un e-mail…</button>
          <button className="lien-btn" onClick={() => setSel(new Set())}>Tout désélectionner</button>
        </div>
      )}
      {envoi && choisis.length > 0 && <EnvoiChoisis c={c} ids={choisis} flash={flash} fini={(r) => { setEnvoi(false); if (r) { setSel(new Set()); onEnvoi?.(); } }} />}
      <div className="ajout-ligne">
        <input aria-label="Adresses e-mail des apprenants" placeholder="Compte Meet ou adresse e-mail (plusieurs : séparées par des virgules)" value={ajout} onChange={(e) => setAjout(e.target.value)} />
        <button className="btn small" onClick={ajouter}>Inscrire</button>
      </div>
      {c.apprenants.length === 0 ? <p className="muted small">Aucun apprenant inscrit.</p> : (
        <div className="table-wrap">
          <table className="t t-pile">
            <thead><tr>
              <th scope="col" className="col-case"><input type="checkbox" aria-label={tousCoches ? 'Tout désélectionner' : `Sélectionner les ${filtres.length} apprenants affichés`} checked={tousCoches} onChange={toutCocher} /></th>
              <th scope="col">Apprenant</th><th scope="col">Accès</th><th scope="col">E-mail</th><th scope="col">Assiduité</th><th scope="col">Lien</th></tr></thead>
            <tbody>
              {liste.length === 0 && <tr><td colSpan={6} className="muted small">Aucun apprenant ne correspond.</td></tr>}
              {liste.map((a) => (
                <tr key={a.id} className={sel.has(a.id) ? 'ligne-choisie' : ''}>
                  <td className="col-case"><input type="checkbox" aria-label={`Sélectionner ${a.nom || a.email}`} checked={sel.has(a.id)} onChange={() => basculer(a.id)} /></td>
                  <td className="pile-plein"><b>{a.nom || a.email}</b><div className="muted small">{a.email}
                    {c.affectation ? ` · ${a.groupe_id ? `groupe ${c.groupes.find((g) => g.id === a.groupe_id)?.nom} · ` : ''}${a.nb_sessions} session${a.nb_sessions > 1 ? 's' : ''}` : ''}</div></td>
                  <td data-label="Accès"><span className={`badge ${a.compte ? '' : 'prog'}`}>{a.compte ? 'Compte Meet' : 'Externe'}</span></td>
                  <td data-label="E-mail">{a.notifie ? <span className="small">prévenu {fmt.short(a.notifie_le)}</span> : <span className="badge presence-absent">non prévenu</span>}
                    {a.a_prevenir && <div className="muted small">sessions changées</div>}</td>
                  <td data-label="Assiduité" className={a.terminees && a.suivies / a.terminees < 0.5 ? 'txt-rouge' : ''}>{a.terminees ? `${a.suivies} / ${a.terminees} sessions` : '—'}</td>
                  <td className="pile-actions"><span className="acts">
                    <button className="btn small" onClick={() => copier(a)}>Copier le lien</button>
                    <button className="btn small" onClick={() => renvoyer(a)}>Renvoyer</button>
                    <button className="btn small" aria-label={`Retirer ${a.nom || a.email}`} onClick={() => retirer(a)}>Retirer</button>
                  </span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted small" style={{ margin: 0 }}>Chaque apprenant reçoit un lien personnel, sans compte Meet : sa présence est comptée à son nom. Pour entrer dans une session, il saisit le code d’accès de la session (dans ses e-mails) ; sans le code, il demande l’accès et vous l’admettez depuis la session (onglet Attente). Un lien se révoque en retirant l’apprenant.</p>
      {!cherche && filtres.length > liste.length && <button className="lien-btn" onClick={() => setTout(true)}>Voir les {c.apprenants.length} apprenants</button>}
    </section>
  );
}

function Emargement({ c, flash }) {
  const possibles = c.seances.filter((s) => s.termine || s.en_cours);
  const [sel, setSel] = useState(possibles.at(-1)?.id || null);
  const [e, setE] = useState(null);
  useEffect(() => {
    if (!sel) return;
    api.get(`/api/classes/${c.id}/seances/${sel}/emargement`).then(setE).catch((x) => flash(x.message, true));
  }, [sel, c.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const corriger = async (l, statut) => {
    try { setE(await api.put(`/api/classes/${c.id}/seances/${sel}/emargement/${l.apprenant_id}`, { statut: statut === '' ? null : statut })); } catch (x) { flash(x.message, true); }
  };
  if (!possibles.length) return <section className="card"><h2>Émargement</h2><p className="muted small" style={{ margin: 0 }}>Disponible dès la première session.</p></section>;
  return (
    <section className="card">
      <div className="card-head">
        <h2>Émargement</h2>
        <select aria-label="Session" value={sel || ''} onChange={(x) => setSel(x.target.value)}>
          {possibles.map((s) => <option key={s.id} value={s.id}>Session {s.numero}</option>)}
        </select>
      </div>
      {e && <>
        <div className="emarg-compte"><span><b>{e.present}</b> présent{e.present > 1 ? 's' : ''}</span><span><b>{e.partiel}</b> partiel{e.partiel > 1 ? 's' : ''}</span><span><b>{e.absent}</b> absent{e.absent > 1 ? 's' : ''}</span></div>
        <ul className="liste-simple">
          {e.lignes.map((l) => (
            <li key={l.apprenant_id}>
              <span>{l.nom}<span className="muted small" style={{ display: 'block' }}>{l.duree_min ? fmt.duree(l.duree_min) : '—'}{l.corrige ? ' · corrigé' : ''}</span></span>
              <select aria-label={`Statut de ${l.nom}`} className={`presence-select ${STATUT[l.statut][1]}`} value={l.corrige ? l.statut : ''} onChange={(x) => corriger(l, x.target.value)}>
                <option value="">{STATUT[l.statut_calcule][0]} (calculé)</option>
                <option value="present">Présent</option><option value="partiel">Partiel</option><option value="absent">Absent</option>
              </select>
            </li>
          ))}
        </ul>
        <div className="acts">
          <a className="btn small" href={`/api/classes/${c.id}/seances/${sel}/emargement.csv`} download>Exporter CSV</a>
          <Link className="btn small" to={`/classes/${c.id}/emargement/${sel}`} target="_blank">Feuille à imprimer (PDF)</Link>
        </div>
        <p className="muted small" style={{ margin: 0 }}>
          {e.en_cours ? 'Session en cours : les chiffres évoluent. ' : ''}Présent à partir de {e.seuil} % de la session ({fmt.duree(e.duree_reelle_min)}), d’après les heures d’arrivée et de départ, reconnexions cumulées.
        </p>
      </>}
    </section>
  );
}

function Supports({ c, setC, flash }) {
  const confirm = useConfirm();
  const input = useRef(null);
  const [busy, setBusy] = useState(false);
  const deposer = async (ev) => {
    const f = ev.target.files?.[0];
    ev.target.value = '';
    if (!f) return;
    const form = new FormData();
    form.append('fichier', f);
    setBusy(true);
    try { await api.upload(`/api/classes/${c.id}/supports`, form); setC(await api.get(`/api/classes/${c.id}`)); flash('Support déposé.'); } catch (e) { flash(e.message, true); }
    setBusy(false);
  };
  const supprimer = async (s) => {
    if (!(await confirm({ titre: `Supprimer « ${s.nom} » ?`, message: 'Les apprenants ne pourront plus le télécharger.', confirmer: 'Supprimer', danger: true }))) return;
    try { await api.del(`/api/classes/${c.id}/supports/${s.id}`); setC(await api.get(`/api/classes/${c.id}`)); } catch (e) { flash(e.message, true); }
  };
  return (
    <section className="card">
      <div className="card-head"><h2>Supports de cours</h2><button className="btn small" disabled={busy} onClick={() => input.current?.click()}>{busy ? 'Envoi…' : 'Déposer'}</button></div>
      <input ref={input} type="file" hidden onChange={deposer} />
      {c.supports.length === 0 && <p className="muted small" style={{ margin: 0 }}>Aucun support. 50 Mo au plus par fichier.</p>}
      <ul className="liste-simple bordee">
        {c.supports.map((s) => {
          const seance = c.seances.find((x) => x.id === s.seance_id);
          return (
            <li key={s.id}>
              <span><a href={s.lien} download><b>{s.nom}</b></a> <span className="muted small">· {taille(s.taille)}</span></span>
              <span className="acts">{seance && <span className="muted small">session {seance.numero}</span>}<button className="btn small" aria-label={`Supprimer ${s.nom}`} onClick={() => supprimer(s)}>Supprimer</button></span>
            </li>
          );
        })}
      </ul>
      <p className="muted small" style={{ margin: 0 }}>Visibles par les apprenants de la classe, pendant toute sa durée.</p>
    </section>
  );
}

function FicheFormateur({ c, setC }) {
  const nav = useNavigate();
  const confirm = useConfirm();
  const [msg, flash] = useFlash();
  const [envois, setEnvois] = useState(0);
  const i = c.indicateurs;
  const p = c.prochaine;
  const archiver = async () => {
    if (!(await confirm({ titre: `Archiver « ${c.nom} » ?`, message: 'Les sessions à venir sont annulées et les apprenants prévenus par e-mail. Les liens personnels cessent de fonctionner.', confirmer: 'Archiver la classe', danger: true }))) return;
    try { await api.del(`/api/classes/${c.id}`); nav('/classes'); } catch (e) { flash(e.message, true); }
  };
  // Suppression définitive : créateur ou administrateur (les co-formateurs archivent seulement)
  const supprimer = async () => {
    if (!(await confirm({
      titre: `Supprimer définitivement « ${c.nom} » ?`,
      message: 'La classe et tout ce qui s’y rattache sont effacés : sessions, apprenants, émargement, supports et rediffusions. Les apprenants des sessions à venir sont prévenus par e-mail. Cette action ne peut pas être annulée : pour garder l’historique, archivez plutôt la classe.',
      confirmer: 'Supprimer définitivement', danger: true
    }))) return;
    try { await api.del(`/api/classes/${c.id}/definitivement`); nav('/classes'); } catch (e) { flash(e.message, true); }
  };
  return (
    <main className="page classe-page" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="page-head">
        <div>
          <Link to="/classes" className="small" style={{ fontWeight: 600, textDecoration: 'none' }}>← Mes classes</Link>
          <h1 style={{ marginTop: 6 }}>{c.nom}</h1>
          <p className="muted" style={{ margin: '4px 0 0' }}>
            {i.terminees < i.seances ? <span className="badge live" style={{ marginRight: 8 }}>En cours</span> : <span className="badge" style={{ marginRight: 8 }}>Terminée</span>}
            {i.seances} session{i.seances > 1 ? 's' : ''} · Formateurs : {c.formateurs.map((f) => f.nom).join(', ')}
          </p>
        </div>
        <div className="page-actions">
          <Link className="btn" to={`/classes/${c.id}/modifier`}>Modifier la classe</Link>
          <Link className="btn" to={`/classes/${c.id}/envois`}>Rapport d’envoi</Link>
          <button className="btn" onClick={archiver}>Archiver</button>
          {c.peut_supprimer && <button className="btn danger" onClick={supprimer}>Supprimer</button>}
          {p && <button className="btn primary" onClick={() => nav(`/reunion/${p.id}`)}>{p.en_cours ? `Rejoindre la session ${p.numero}` : `Démarrer la session ${p.numero}`}</button>}
        </div>
      </div>
      {msg && <div className={msg.erreur ? 'error' : 'notice'} role={msg.erreur ? 'alert' : 'status'}>{msg.texte}</div>}
      <BandeauEnvois classeId={c.id} rafraichir={envois} onFin={async () => setC(await api.get(`/api/classes/${c.id}`))} />
      {c.a_prevenir > 0 && (
        <div className="notice" role="status">
          Les sessions de {c.a_prevenir} apprenant{c.a_prevenir > 1 ? 's ont' : ' a'} changé depuis leur dernier e-mail.{' '}
          <Link to={`/classes/${c.id}/affectation`}>Les prévenir depuis l’affectation</Link>
        </div>
      )}

      <div className="kpis classe-kpis">
        <div className="kpi"><div className="l">Apprenants inscrits</div><div className="v">{i.apprenants}</div><div className="s">{i.comptes} compte{i.comptes > 1 ? 's' : ''} Meet · {i.externes} externe{i.externes > 1 ? 's' : ''}</div></div>
        <div className="kpi"><div className="l">Sessions</div><div className="v">{i.terminees} / {i.seances}</div><div className="s">{p ? `prochaine : ${fmt.date(p.debut)}` : 'aucune à venir'}</div></div>
        <div className="kpi"><div className="l">Assiduité moyenne</div><div className={`v ${i.assiduite != null && i.assiduite >= 75 ? 'txt-vert' : ''}`}>{i.assiduite == null ? '—' : `${i.assiduite} %`}</div><div className="s">présent = au moins {c.seuil_presence} % de la session</div></div>
        <div className="kpi"><div className="l">Rediffusions disponibles</div><div className="v">{i.rediffusions}</div><div className="s">téléchargeables {c.conservation_jours} jours</div></div>
      </div>

      <div className="classe-grille">
        <div className="classe-col">
          <Seances c={c} setC={setC} flash={flash} />
          <Apprenants c={c} setC={setC} flash={flash} onEnvoi={async () => { setEnvois((n) => n + 1); setC(await api.get(`/api/classes/${c.id}`)); }} />
        </div>
        <div className="classe-col">
          <Emargement c={c} flash={flash} />
          <Supports c={c} setC={setC} flash={flash} />
          <SondagesClasse c={c} flash={flash} />
          <section className="card">
            <h2>Règles de la classe</h2>
            <ul className="regles">
              <li>Mode cours : seuls les formateurs publient caméra, micro et écran ; un apprenant parle quand on lui donne la parole.</li>
              <li>{c.enregistrement_auto ? 'Enregistrement automatique de chaque session, avec bandeau visible par tous.' : 'Pas d’enregistrement automatique : vous pouvez enregistrer depuis la session.'}</li>
              <li>Rediffusion téléchargeable par les apprenants inscrits pendant {c.conservation_jours} jours, puis supprimée.</li>
              <li>Présent à partir de {c.seuil_presence} % de la durée de la session.</li>
            </ul>
          </section>
        </div>
      </div>
    </main>
  );
}

export default function Classe() {
  const { id } = useParams();
  const nav = useNavigate();
  const [c, setC] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { api.get(`/api/classes/${id}`).then(setC).catch((e) => setErr(e.message)); }, [id]);
  // ancien lien /classes/<numéro> : l'adresse est remplacée par la référence de la classe
  useEffect(() => { if (c && c.id !== id) nav(`/classes/${c.id}`, { replace: true }); }, [c, id, nav]);
  if (err) return <div className="page"><div className="error">{err}</div></div>;
  if (!c) return <div className="waiting"><div className="spinner" /></div>;
  if (c.role === 'formateur') return <FicheFormateur c={c} setC={setC} />;
  return <VueApprenant c={c} rejoindre={(s) => nav(`/reunion/${s.id}`)} />;
}

// Feuille d'émargement à imprimer (ou enregistrer en PDF depuis le navigateur)
export function FeuilleEmargement() {
  const { id, seance } = useParams();
  const [e, setE] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { api.get(`/api/classes/${id}/seances/${seance}/emargement`).then(setE).catch((x) => setErr(x.message)); }, [id, seance]);
  if (err) return <div className="page"><div className="error">{err}</div></div>;
  if (!e) return <div className="waiting"><div className="spinner" /></div>;
  return (
    <div className="feuille">
      <div className="feuille-actions"><button className="btn primary" onClick={() => window.print()}>Imprimer ou enregistrer en PDF</button></div>
      <header className="feuille-tete"><Marque /><div><h1>Feuille d’émargement</h1><p>{e.classe} · Session {e.numero}{e.titre ? ` · ${e.titre}` : ''}</p>
        <p>{fmt.date(e.debut)} · durée réelle {fmt.duree(e.duree_reelle_min)} · présent à partir de {e.seuil} %</p></div></header>
      <table className="t t-pile feuille-table">
        <thead><tr><th scope="col">Apprenant</th><th scope="col">E-mail</th><th scope="col">Accès</th><th scope="col">Durée</th><th scope="col">Statut</th></tr></thead>
        <tbody>
          {e.lignes.map((l) => (
            <tr key={l.apprenant_id}><td className="pile-plein"><b>{l.nom}</b></td><td data-label="E-mail">{l.email}</td><td data-label="Accès">{l.compte ? 'Compte Meet' : 'Externe'}</td>
              <td data-label="Durée">{l.duree_min ? fmt.duree(l.duree_min) : '—'}</td><td data-label="Statut">{STATUT[l.statut][0]}{l.corrige ? ' (corrigé)' : ''}</td></tr>
          ))}
        </tbody>
      </table>
      <p className="small">{e.present} présent(s) · {e.partiel} partiel(s) · {e.absent} absent(s). Durées calculées d’après les heures d’arrivée et de départ enregistrées par OpenDevOps Meet.</p>
    </div>
  );
}
