import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api, fmt } from '../api.js';
import { useConfirm } from '../components/Dialog.jsx';
import { BandeauEnvois } from '../components/Envois.jsx';

// Affectation des apprenants aux sessions d'une classe : grille (apprenants × sessions) ou vue par session.
// Chaque changement est enregistré aussitôt ; « Enregistrer et prévenir » écrit aux apprenants concernés.

const JOUR = new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', month: 'short' });
const jour = (iso) => (iso ? JOUR.format(new Date(iso)) : 'date à venir');
const initiales = (a) => (a.nom || a.email).split(/[\s.@_-]+/).filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join('');
const court = (a) => {
  if (!a.nom) return a.email;
  const [p, ...r] = a.nom.split(' ');
  return r.length ? `${p[0]}. ${r.join(' ')}` : a.nom;
};
const SANS = 'sans';

function useGrille(id) {
  const [g, setG] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { api.get(`/api/classes/${id}/affectations`).then(setG).catch((e) => setErr(e.message)); }, [id]);
  return [g, setG, err];
}

function Places({ s }) {
  const txt = s.places != null ? `${s.affectes} / ${s.places}` : `${s.affectes}`;
  return (
    <span className={`places ${s.complete ? 'pleine' : ''}`}>
      {txt}{s.complete ? ' · complète' : ''}{s.attente ? ` · ${s.attente} en attente` : ''}
    </span>
  );
}

// Réglages d'une session : groupe et places
function ReglageSession({ g, s, onClose, appliquer }) {
  const [groupe, setGroupe] = useState(s.groupe_id ?? '');
  const [places, setPlaces] = useState(s.places ?? '');
  const enregistrer = () => appliquer(`/api/classes/${g.classe.id}/seances/${s.id}`, {
    ...(groupe === '' ? { groupe_tous: true } : { groupe_id: Number(groupe) }), places: places === '' ? 0 : Number(places),
  }, onClose);
  return (
    <div className="reglage-session" role="group" aria-label={`Réglages de la session ${s.numero}`}>
      <b>Session {s.numero}{s.titre ? ` · ${s.titre}` : ''}</b>
      <label className="field">Pour
        <select value={groupe} onChange={(e) => setGroupe(e.target.value)}>
          <option value="">Tous les groupes</option>
          {g.groupes.map((x) => <option key={x.id} value={x.id}>Groupe {x.nom}</option>)}
        </select>
      </label>
      <label className="field">Places (vide : sans limite)
        <input type="number" min={1} max={1000} value={places} onChange={(e) => setPlaces(e.target.value)} />
      </label>
      <span className="acts"><button className="btn small primary" onClick={enregistrer}>Enregistrer</button>
        <button className="btn small" onClick={onClose}>Annuler</button></span>
      <span className="muted small">Changer le groupe recalcule les apprenants de la session (les choix faits à la main restent). Moins de places met les derniers affectés en liste d’attente.</span>
    </div>
  );
}

function Cellule({ a, s, changer }) {
  const c = a.sessions[String(s.id)];
  const libelle = `${a.nom || a.email}, session ${s.numero} : ${c ? (c.statut === 'attente' ? `liste d’attente, rang ${c.rang}` : 'affecté') : 'non affecté'}`;
  return (
    <td className="af-cell">
      <button className={`af-case ${c ? c.statut : ''} ${c?.source === 'manuel' ? 'manuel' : ''}`} disabled={s.termine} aria-label={libelle}
        aria-pressed={Boolean(c)} title={c?.source === 'manuel' ? 'Choix manuel' : c ? 'Session du groupe' : ''}
        onClick={() => changer([{ apprenant_id: a.id, room_id: s.id, affecte: !c }])}>
        {c ? (c.statut === 'attente' ? `A${c.rang ?? ''}` : '✓') : ''}
      </button>
    </td>
  );
}

function Grille({ g, changer, appliquer, filtres }) {
  const [reglage, setReglage] = useState(null);
  const [pourGroupe, setPourGroupe] = useState({});
  const sections = [...g.groupes.map((x) => ({ ...x, cle: x.id })), { id: null, cle: SANS, nom: 'Sans groupe', libelle: '' }]
    .map((gr) => ({ ...gr, apprenants: filtres(g.apprenants).filter((a) => (a.groupe_id ?? null) === gr.id) }))
    .filter((gr) => gr.apprenants.length);
  const affecterGroupe = (gr) => {
    const rid = Number(pourGroupe[gr.cle]);
    if (!rid) return;
    changer(gr.apprenants.filter((a) => !a.sessions[String(rid)]).map((a) => ({ apprenant_id: a.id, room_id: rid, affecte: true })));
  };
  const reglee = g.sessions.find((s) => s.id === reglage);
  return (
    <>
      {reglee && <ReglageSession g={g} s={reglee} onClose={() => setReglage(null)} appliquer={appliquer} />}
      <div className="table-wrap af-wrap">
        <table className="t af-grille">
          <thead>
            <tr>
              <th scope="col" className="af-nom">Apprenant</th>
              {g.sessions.map((s) => (
                <th key={s.id} scope="col" className={`af-tete ${s.termine ? 'passee' : ''}`}>
                  <button className="lien-btn" onClick={() => setReglage(s.id)} disabled={s.termine} aria-label={`Réglages de la session ${s.numero}`}>
                    <b>{s.numero}</b>
                  </button>
                  <span className="small">{jour(s.debut)}</span>
                  {s.titre && <span className="small muted af-theme">{s.titre}</span>}
                  <span className="badge">{s.groupe_id ? g.groupes.find((x) => x.id === s.groupe_id)?.nom : 'Tous'}</span>
                  <Places s={s} />
                </th>
              ))}
              <th scope="col">Total</th>
            </tr>
          </thead>
          {sections.map((gr) => (
            <tbody key={gr.cle}>
              <tr className="af-groupe">
                <th colSpan={g.sessions.length + 2} scope="rowgroup">
                  <span><b>{gr.id ? `Groupe ${gr.nom}` : gr.nom}</b>{gr.libelle ? ` · ${gr.libelle}` : ''} · {gr.apprenants.length} apprenant{gr.apprenants.length > 1 ? 's' : ''}</span>
                  <span className="acts">
                    <select aria-label={`Session à affecter au ${gr.nom}`} value={pourGroupe[gr.cle] || ''} onChange={(e) => setPourGroupe({ ...pourGroupe, [gr.cle]: e.target.value })}>
                      <option value="">Affecter le groupe à…</option>
                      {g.sessions.filter((s) => !s.termine).map((s) => <option key={s.id} value={s.id}>Session {s.numero}</option>)}
                    </select>
                    <button className="btn small" disabled={!pourGroupe[gr.cle]} onClick={() => affecterGroupe(gr)}>Affecter</button>
                  </span>
                </th>
              </tr>
              {gr.apprenants.map((a) => (
                <tr key={a.id}>
                  <th scope="row" className="af-nom"><b>{a.nom || a.email}</b><span className="muted small">{a.organisation || a.email}</span></th>
                  {g.sessions.map((s) => <Cellule key={s.id} a={a} s={s} changer={changer} />)}
                  <td className="af-total">{a.nb}</td>
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </div>
      <p className="muted small af-legende"><span className="af-case affecte">✓</span> affecté · <span className="af-case affecte manuel">✓</span> choix manuel (hors groupe ou ajouté) · <span className="af-case attente">A1</span> liste d’attente (rang) · cliquez une case pour affecter ou retirer, un numéro de session pour ses réglages.</p>
    </>
  );
}

// Vue par session : glisser-déposer, ou menu « Déplacer vers » (clavier, écran tactile)
function ParSession({ g, changer, filtres }) {
  const [survol, setSurvol] = useState(null);
  const aff = filtres(g.apprenants);
  const sansSession = aff.filter((a) => !Object.keys(a.sessions).length);
  const attente = aff.flatMap((a) => Object.entries(a.sessions).filter(([, c]) => c.statut === 'attente')
    .map(([rid, c]) => ({ a, s: g.sessions.find((x) => String(x.id) === rid), rang: c.rang })));
  const deplacer = (aid, de, vers) => {
    const ch = [];
    if (de) ch.push({ apprenant_id: aid, room_id: de, affecte: false });
    if (vers) ch.push({ apprenant_id: aid, room_id: vers, affecte: true });
    if (ch.length) changer(ch);
  };
  const deposer = (vers) => (e) => {
    e.preventDefault(); setSurvol(null);
    try {
      const { aid, de } = JSON.parse(e.dataTransfer.getData('application/json'));
      if (de !== vers) deplacer(aid, de, vers);
    } catch { /* glissé depuis ailleurs */ }
  };
  const cible = (k) => ({
    onDragOver: (e) => { e.preventDefault(); setSurvol(k); },
    onDragLeave: () => setSurvol(null),
    onDrop: deposer(k === 'aucune' ? null : k),
  });
  const Puce = ({ a, de }) => (
    <li className="puce" draggable onDragStart={(e) => e.dataTransfer.setData('application/json', JSON.stringify({ aid: a.id, de }))}>
      <span className="puce-ini" aria-hidden="true">{initiales(a)}</span><span className="puce-nom" title={a.email}>{court(a)}</span>
      <select className="puce-menu" aria-label={`Déplacer ${a.nom || a.email}`} value="" onChange={(e) => {
        const v = e.target.value; deplacer(a.id, de, v === 'retirer' ? null : Number(v));
      }}>
        <option value="">⋯</option>
        {g.sessions.filter((s) => s.id !== de && !s.termine && !a.sessions[String(s.id)]).map((s) => <option key={s.id} value={s.id}>{de ? 'Déplacer vers' : 'Affecter à'} la session {s.numero}</option>)}
        {de && <option value="retirer">Retirer de la session {g.sessions.find((x) => x.id === de)?.numero}</option>}
      </select>
    </li>
  );
  return (
    <div className="af-sessions">
      <aside className="af-colonne">
        <section className={`card af-depot ${survol === 'aucune' ? 'survol' : ''}`} {...cible('aucune')}>
          <h2>À affecter <span className="badge">{sansSession.length}</span></h2>
          {sansSession.length ? <ul className="puces">{sansSession.map((a) => <Puce key={a.id} a={a} de={null} />)}</ul>
            : <p className="muted small" style={{ margin: 0 }}>Chaque apprenant a au moins une session.</p>}
          <p className="muted small" style={{ margin: 0 }}>Déposez ici pour retirer d’une session.</p>
        </section>
        <section className="card">
          <h2>Liste d’attente <span className="badge">{attente.length}</span></h2>
          {attente.length ? (
            <ul className="liste-simple">
              {attente.map(({ a, s, rang }) => <li key={`${a.id}-${s.id}`}><span><b>{a.nom || a.email}</b><span className="muted small" style={{ display: 'block' }}>session {s.numero} · rang {rang}</span></span></li>)}
            </ul>
          ) : <p className="muted small" style={{ margin: 0 }}>Personne en attente.</p>}
          <p className="muted small" style={{ margin: 0 }}>Le premier prend la place qui se libère.</p>
        </section>
      </aside>
      <div className="af-cartes">
        {g.sessions.map((s) => {
          const membres = aff.filter((a) => a.sessions[String(s.id)]?.statut === 'affecte');
          return (
            <section key={s.id} className={`card af-carte ${s.complete ? 'pleine' : ''} ${survol === s.id ? 'survol' : ''} ${s.termine ? 'passee' : ''}`}
              {...(s.termine ? {} : cible(s.id))}>
              <div className="af-carte-tete">
                <div><b>{s.numero}{s.titre ? ` · ${s.titre}` : ''}</b><span className="muted small" style={{ display: 'block' }}>{fmt.jourHeure(s.debut, s.duree_min)}</span></div>
                <span className="badge">{s.groupe_id ? `Groupe ${g.groupes.find((x) => x.id === s.groupe_id)?.nom}` : 'Tous'}</span>
              </div>
              <Places s={s} />
              <ul className="puces">{membres.map((a) => <Puce key={a.id} a={a} de={s.id} />)}</ul>
              {!s.termine && !s.complete && s.places != null && <div className="af-depot-ici">Déposez ici · {s.places - s.affectes} place{s.places - s.affectes > 1 ? 's' : ''}</div>}
              {s.termine && <span className="muted small">Session passée : l’affectation ne change plus.</span>}
            </section>
          );
        })}
      </div>
    </div>
  );
}

function Groupes({ g, appliquer }) {
  const confirm = useConfirm();
  const [nom, setNom] = useState('');
  const [libelle, setLibelle] = useState('');
  const ajouter = () => nom.trim() && appliquer(`/api/classes/${g.classe.id}/groupes`, { nom: nom.trim(), libelle }, () => { setNom(''); setLibelle(''); }, 'post');
  const supprimer = async (x) => {
    if (!(await confirm({ titre: `Supprimer le groupe ${x.nom} ?`, message: 'Ses apprenants restent inscrits, sans groupe ; ses sessions s’ouvrent à tous les apprenants.', confirmer: 'Supprimer le groupe', danger: true }))) return;
    appliquer(`/api/classes/${g.classe.id}/groupes/${x.id}`, null, null, 'del');
  };
  return (
    <section className="card">
      <h2>Groupes</h2>
      <ul className="liste-simple">
        {g.groupes.map((x) => (
          <li key={x.id}><span><b>Groupe {x.nom}</b>{x.libelle ? ` · ${x.libelle}` : ''}<span className="muted small" style={{ display: 'block' }}>{x.apprenants} apprenant{x.apprenants > 1 ? 's' : ''} · sessions {g.sessions.filter((s) => !s.groupe_id || s.groupe_id === x.id).map((s) => s.numero).join(', ') || 'aucune'}</span></span>
            <button className="btn small" aria-label={`Supprimer le groupe ${x.nom}`} onClick={() => supprimer(x)}>Supprimer</button></li>
        ))}
      </ul>
      <div className="ajout-ligne">
        <input aria-label="Nom du groupe" placeholder="Nom (A, B…)" maxLength={40} value={nom} onChange={(e) => setNom(e.target.value)} style={{ maxWidth: 120 }} />
        <input aria-label="Description du groupe" placeholder="Description (facultatif)" value={libelle} onChange={(e) => setLibelle(e.target.value)} />
        <button className="btn small" onClick={ajouter}>Ajouter</button>
      </div>
      <p className="muted small" style={{ margin: 0 }}>Un groupe donne à ses apprenants les sessions réservées au groupe et celles ouvertes à tous. Le groupe d’un apprenant se choisit dans sa ligne ci-dessous ou par l’import Excel.</p>
    </section>
  );
}

function GroupeApprenants({ g, appliquer, filtres }) {
  const [tout, setTout] = useState(false);
  const liste = filtres(g.apprenants);
  const vus = tout ? liste : liste.slice(0, 10);
  return (
    <section className="card">
      <h2>Groupe de chaque apprenant</h2>
      <ul className="liste-simple">
        {vus.map((a) => (
          <li key={a.id}><span><b>{a.nom || a.email}</b><span className="muted small" style={{ display: 'block' }}>{a.nb} session{a.nb > 1 ? 's' : ''}</span></span>
            <select aria-label={`Groupe de ${a.nom || a.email}`} value={a.groupe_id ?? ''} onChange={(e) => appliquer(`/api/classes/${g.classe.id}/apprenants/${a.id}`,
              e.target.value === '' ? { sans_groupe: true } : { groupe_id: Number(e.target.value) })}>
              <option value="">Sans groupe</option>
              {g.groupes.map((x) => <option key={x.id} value={x.id}>Groupe {x.nom}</option>)}
            </select></li>
        ))}
      </ul>
      {liste.length > vus.length && <button className="lien-btn" onClick={() => setTout(true)}>Voir les {liste.length} apprenants</button>}
    </section>
  );
}

export default function Affectation() {
  const { id } = useParams();
  const nav = useNavigate();
  const confirm = useConfirm();
  const [g, setG, err] = useGrille(id);
  const [vue, setVue] = useState('grille');
  const [q, setQ] = useState('');
  const [orga, setOrga] = useState('');
  const [msg, setMsg] = useState(null);
  const organisations = useMemo(() => [...new Set((g?.apprenants || []).map((a) => a.organisation).filter(Boolean))].sort(), [g]);
  if (err) return <div className="page"><div className="error">{err}</div></div>;
  if (!g) return <div className="waiting"><div className="spinner" /></div>;

  const filtres = (liste) => liste.filter((a) => (!orga || a.organisation === orga)
    && (!q || `${a.nom} ${a.email} ${a.organisation}`.toLowerCase().includes(q.toLowerCase())));
  const changer = async (changements) => {
    if (!changements.length) return;
    setMsg(null);
    try {
      const r = await api.put(`/api/classes/${id}/affectations`, { changements });
      setG(r);
      const att = (r.resultat || []).filter((x) => x.statut === 'attente').length;
      if (att) setMsg({ texte: `${att} apprenant${att > 1 ? 's' : ''} en liste d’attente : la session est complète.` });
    } catch (e) { setMsg({ texte: e.message, erreur: true }); }
  };
  const appliquer = async (url, body, apres, methode = 'patch') => {
    setMsg(null);
    try {
      const r = methode === 'post' ? await api.post(url, body) : methode === 'del' ? await api.del(url) : await api.patch(url, body);
      setG(r.sessions ? r : await api.get(`/api/classes/${id}/affectations`));
      apres?.();
    } catch (e) { setMsg({ texte: e.message, erreur: true }); }
  };
  const prevenir = async () => {
    const n = g.a_prevenir;
    if (!(await confirm({ titre: `Prévenir ${n} apprenant${n > 1 ? 's' : ''} ?`, message: 'Chacun reçoit un e-mail avec ses sessions à venir (et sa place en liste d’attente). Les e-mails partent par la file d’envoi : vous suivez la progression.', confirmer: `Envoyer ${n} e-mail${n > 1 ? 's' : ''}` }))) return;
    try { const r = await api.post(`/api/classes/${id}/affectations/prevenir`); nav(`/envois/${r.lot}`); } catch (e) { setMsg({ texte: e.message, erreur: true }); }
  };
  const nbGroupes = g.groupes.length;
  return (
    <main className="page" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="page-head">
        <div>
          <Link to={`/classes/${id}`} className="small" style={{ fontWeight: 600, textDecoration: 'none' }}>← {g.classe.nom}</Link>
          <h1 style={{ marginTop: 6 }}>Affectation aux sessions</h1>
          <p className="muted" style={{ margin: '4px 0 0' }}>
            {g.apprenants.length} apprenant{g.apprenants.length > 1 ? 's' : ''} · {g.sessions.length} session{g.sessions.length > 1 ? 's' : ''} · {nbGroupes} groupe{nbGroupes > 1 ? 's' : ''}.
            {' '}{g.affectation ? 'Chaque apprenant ne voit et ne rejoint que ses sessions ; l’émargement ne compte que celles-ci.' : 'Pour l’instant, chaque apprenant suit toutes les sessions : le premier changement active l’affectation.'}
          </p>
        </div>
        <div className="page-actions">
          <Link className="btn" to={`/classes/${id}/import`}>Importer un fichier Excel</Link>
          <a className="btn" href={`/api/classes/${id}/affectations.xlsx`} download>Exporter en Excel</a>
          <button className="btn primary" disabled={!g.a_prevenir} onClick={prevenir}>
            {g.a_prevenir ? `Enregistrer et prévenir (${g.a_prevenir})` : 'Rien à prévenir'}
          </button>
        </div>
      </div>
      <BandeauEnvois classeId={id} />
      {msg && <div className={msg.erreur ? 'error' : 'notice'} role={msg.erreur ? 'alert' : 'status'}>{msg.texte}</div>}
      <div className="af-barre">
        <div className="onglets-filtre" role="tablist" aria-label="Vue">
          <button role="tab" aria-selected={vue === 'grille'} className={`onglet ${vue === 'grille' ? 'actif' : ''}`} onClick={() => setVue('grille')}>Grille</button>
          <button role="tab" aria-selected={vue === 'session'} className={`onglet ${vue === 'session' ? 'actif' : ''}`} onClick={() => setVue('session')}>Par session</button>
          <button role="tab" aria-selected={vue === 'groupes'} className={`onglet ${vue === 'groupes' ? 'actif' : ''}`} onClick={() => setVue('groupes')}>Groupes</button>
        </div>
        <input className="input" type="search" aria-label="Rechercher un apprenant" placeholder="Rechercher" value={q} onChange={(e) => setQ(e.target.value)} />
        {organisations.length > 0 && (
          <select className="input" aria-label="Organisation" value={orga} onChange={(e) => setOrga(e.target.value)}>
            <option value="">Toutes les organisations</option>
            {organisations.map((o) => <option key={o}>{o}</option>)}
          </select>
        )}
      </div>
      {g.sessions.length === 0 && vue !== 'groupes' ? <div className="card"><p className="muted small" style={{ margin: 0 }}>Aucune session à venir : ajoutez des sessions dans la fiche de la classe.</p></div>
        : vue === 'grille' ? <Grille g={g} changer={changer} appliquer={appliquer} filtres={filtres} />
          : vue === 'session' ? <ParSession g={g} changer={changer} filtres={filtres} />
            : <div className="row"><div style={{ flex: '1 1 380px' }}><Groupes g={g} appliquer={appliquer} /></div>
              <div style={{ flex: '1 1 380px' }}><GroupeApprenants g={g} appliquer={appliquer} filtres={filtres} /></div></div>}
    </main>
  );
}
