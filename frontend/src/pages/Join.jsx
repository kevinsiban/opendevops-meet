import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api, fmt } from '../api.js';
import { useAuth } from '../auth.jsx';
import { Marque } from '../components/Layout.jsx';
import { useConfirm } from '../components/Dialog.jsx';
import { Apercu, Fin, MeetingRoom, useAppareils } from '../components/Meeting.jsx';
import { useEffet } from '../effets.js';

// « Kubernetes — administration · session 4 » pour une session de classe
export const titreSalon = (r) => (r?.classe ? `${r.classe.nom} · session ${r.classe.numero ?? ''}`.trim() : r?.nom);

function Entete({ children }) {
  return <header className="topbar simple"><Marque />{children}</header>;
}

// « La réunion est en cours · 5 participants »
function EtatReunion({ demarre, presents }) {
  if (!demarre) return <div className="etat-reunion attente">La réunion n’a pas encore commencé</div>;
  return (
    <div className="etat-reunion"><span aria-hidden="true" />La réunion est en cours{presents ? ` · ${presents} participant${presents > 1 ? 's' : ''}` : ''}</div>
  );
}

function quand(info) {
  const q = info.debut ? fmt.jourHeure(info.debut, info.duree_min) : '';
  return [q, `organisé par ${info.organisateur}`].filter(Boolean).join(' · ');
}

// Membre ou organisateur connecté : /reunion/:id
export function MemberJoin() {
  const { id } = useParams();
  const { user } = useAuth();
  const nav = useNavigate();
  const [room, setRoom] = useState(null);
  const [err, setErr] = useState('');
  const [conn, setConn] = useState(null);
  const [choices, setChoices] = useState(null);
  const [waitStart, setWaitStart] = useState(false);
  const [fin, setFin] = useState(null);
  const [nom, setNom] = useState(user.nom);
  const timer = useRef(null);
  const confirm = useConfirm();
  const app = useAppareils({ micOff: room?.micros_coupes });
  const effet = useEffet({ cle: `salon-${id}`, defaut: room?.arriere_plan || '', attendre: !room });

  const charger = () => api.get(`/api/rooms/${id}`).then((r) => {
    // ancien lien /reunion/<numéro> : l'adresse est remplacée par la référence de la salle de réunion
    if (r.id !== id) { nav(`/reunion/${r.id}`, { replace: true }); return; }
    setRoom(r);
  }).catch((e) => setErr(e.message));
  useEffect(() => {
    charger();
    return () => clearInterval(timer.current);
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const enter = async (e) => {
    e?.preventDefault();
    if (room.peut_gerer && room.statut !== 'en_cours' && !(await confirm(room.classe ? {
      titre: `Démarrer la session ${room.classe.numero ?? ''} ?`.replace('  ', ' '),
      message: `Les apprenants reçoivent un e-mail et entrent directement, en mode cours${room.enregistrement_auto ? ' ; la session est enregistrée' : ''}.`,
      confirmer: 'Démarrer la session',
    } : {
      titre: `Démarrer « ${room.nom} » ?`,
      message: `La réunion s’ouvre maintenant : ${room.nb_invites ? 'les invités reçoivent un e-mail, les externes entrent après votre accord en salle d’attente.' : 'les participants pourront entrer.'}`,
      confirmer: 'Démarrer la réunion',
    }))) return;
    setErr(''); setChoices(app.choix(nom.trim() || user.nom)); setFin(null);
    const path = room.peut_gerer ? 'start' : 'join';
    try {
      setConn(await api.post(`/api/rooms/${id}/${path}`));
      setWaitStart(false);
      clearInterval(timer.current);
    } catch (ex) {
      if (ex.status === 409 && !room.peut_gerer) {
        // pas encore démarrée : on réessaie toutes les 5 secondes
        setWaitStart(true);
        clearInterval(timer.current);
        timer.current = setInterval(async () => {
          try { setConn(await api.post(`/api/rooms/${id}/join`)); setWaitStart(false); clearInterval(timer.current); } catch { /* attendre */ }
        }, 5000);
      } else setErr(ex.message);
    }
  };

  const quitter = (info) => { setConn(null); setFin(info); charger(); };

  if (fin) {
    return (
      <Fin info={fin} room={room} titre={titreSalon(room)}
        rejoindre={room?.statut === 'en_cours' ? () => enter() : null}
        actions={room?.classe
          ? <Link className="btn grand" to={`/classes/${room.classe.id}`}>Retour à la classe</Link>
          : <Link className="btn grand" to="/">Retour à mes salles de réunions</Link>}
        programmer={room?.peut_gerer && !room.classe ? () => nav('/salons/nouveau') : null} />
    );
  }
  if (conn && choices) {
    const badge = !room.peut_gerer ? null
      : room.classe ? 'Vous animez' : room.organisateur.id === user.id ? 'Vous organisez' : 'Vous gérez cette réunion';
    return <MeetingRoom conn={conn} title={titreSalon(room)} roomId={room.id} manage={room.peut_gerer} choices={choices} onLeave={quitter} badge={badge} depuis={conn.salon?.en_cours_depuis} effet={effet} />;
  }
  const objet = room?.classe ? 'la session' : 'la réunion';
  const libelle = room?.peut_gerer && room.statut !== 'en_cours' ? `Démarrer ${objet}` : `Rejoindre ${objet}`;
  return (
    <div className="prejoin-page">
      <Entete>{room?.classe
        ? <Link className="btn" to={`/classes/${room.classe.id}`}>Ma classe</Link>
        : <Link className="btn" to="/">Mes salles de réunions</Link>}</Entete>
      <main className="prejoin">
        {room ? <Apercu app={app} nom={nom} effet={effet} /> : <div className="waiting"><div className="spinner" /></div>}
        <form className="prejoin-carte" onSubmit={enter}>
          {err && <div className="error" role="alert">{err}</div>}
          {room && <>
            <div className="prejoin-tete">
              <span className="eyebrow">{room.classe ? (room.peut_gerer ? 'Vous animez' : 'Classe virtuelle') : room.peut_gerer ? 'Vous organisez' : 'Invitation'}</span>
              <h1>{titreSalon(room)}</h1>
              <p>{quand({ ...room, organisateur: room.organisateur.nom })}</p>
              {room.classe && room.mode_cours && <p className="help">Mode cours : {room.peut_gerer ? 'les apprenants lèvent la main, vous leur donnez la parole.' : 'votre micro et votre caméra restent coupés ; levez la main pour demander la parole.'}</p>}
            </div>
            {(room.statut === 'en_cours' || !room.peut_gerer) && <EtatReunion demarre={room.statut === 'en_cours'} presents={room.nb_presents} />}
            {room.description && <p className="prejoin-desc">{room.description}</p>}
            <label className="field">Votre nom
              <input value={nom} onChange={(e) => setNom(e.target.value)} required minLength={2} />
            </label>
            {waitStart
              ? <div className="notice">La réunion n’a pas encore commencé. Vous entrerez automatiquement dès que l’organisateur l’aura démarrée.</div>
              : <button className="btn primary block grand" disabled={nom.trim().length < 2}>{libelle}</button>}
            {room.peut_gerer && !room.classe && (
              <div className="prejoin-lien">
                <span>Lien pour les invités externes</span>
                <span className="readonly">{room.lien}</span>
                <span>Code d’accès : <b>{room.code_acces}</b></span>
              </div>
            )}
          </>}
        </form>
      </main>
    </div>
  );
}

// Invité externe : /i/:token (lien reçu par e-mail)
export function GuestJoin() {
  const { token } = useParams();
  const nav = useNavigate();
  const [info, setInfo] = useState(null);
  const [err, setErr] = useState('');
  const [code, setCode] = useState('');
  const [nom, setNom] = useState('');
  const [state, setState] = useState('form'); // form | attente | reunion | refuse | fini
  const [conn, setConn] = useState(null);
  const [choices, setChoices] = useState(null);
  const [fin, setFin] = useState(null);
  const poll = useRef(null);
  const app = useAppareils({ micOff: true });
  const effet = useEffet({ cle: `invitation-${token}`, defaut: info?.arriere_plan || '', externe: true, attendre: !info });

  const charger = () => api.get(`/api/invitation/${token}`).then((i) => {
    if (i.compte) nav(`/reunion/${i.compte.room_id}`, { replace: true });
    else setInfo(i);
  }).catch((e) => setErr(e.message));
  useEffect(() => {
    charger();
    return () => clearInterval(poll.current);
  }, [token, nav]); // eslint-disable-line react-hooks/exhaustive-deps

  const handle = (r) => {
    if (r.statut === 'admis') { clearInterval(poll.current); setConn(r); setState('reunion'); }
    else if (r.statut === 'refuse') { clearInterval(poll.current); setState('refuse'); }
    else setState('attente');
  };

  const ask = async (e) => {
    e?.preventDefault();
    setErr(''); setChoices(app.choix(nom.trim()));
    try {
      const r = await api.post(`/api/invitation/${token}/demande`, { nom: nom.trim(), code });
      handle(r);
      if (r.statut === 'attente') {
        poll.current = setInterval(async () => {
          try { handle(await api.get(`/api/invitation/${token}/demande/${r.ticket}`)); } catch { /* réessayer */ }
        }, 2500);
      }
    } catch (ex) { setErr(ex.message); }
  };

  if (state === 'reunion') {
    return <MeetingRoom conn={conn} title={info.nom} manage={false} choices={choices} depuis={conn.salon?.en_cours_depuis}
      effet={effet} onLeave={(i) => { setFin(i); setState('fini'); charger(); }} />;
  }
  if (state === 'fini') {
    return <Fin info={fin} titre={info.nom} organisateur={info.organisateur} invite
      rejoindre={fin?.raison !== 'terminee' ? () => { setFin(null); setState('form'); } : null} />;
  }
  if (state === 'refuse') return <Fin info={{ raison: 'refuse' }} titre={info.nom} organisateur={info.organisateur} invite />;

  return (
    <div className="prejoin-page">
      <Entete />
      <main className="prejoin">
        {info ? <Apercu app={app} nom={nom} effet={effet} /> : <div className="waiting">{!err && <div className="spinner" />}</div>}
        <form className="prejoin-carte" onSubmit={ask}>
          {err && <div className="error" role="alert">{err}</div>}
          {info && <>
            <div className="prejoin-tete">
              <span className="eyebrow">Invitation</span>
              <h1>{info.nom}</h1>
              <p>{quand(info)}</p>
            </div>
            <EtatReunion demarre={info.demarre} presents={info.nb_presents} />
            {state === 'attente' ? (
              <div className="waiting salle"><div className="spinner" /><b>Vous êtes en salle d’attente</b><span className="muted">L’organisateur va vous faire entrer.</span></div>
            ) : (
              <>
                <label className="field">Votre nom
                  <input value={nom} onChange={(e) => setNom(e.target.value)} autoComplete="name" required minLength={2} />
                </label>
                <label className="field">Code d’accès
                  <input inputMode="numeric" autoComplete="one-time-code" placeholder="6 chiffres reçus par e-mail" value={code} onChange={(e) => setCode(e.target.value)} required />
                </label>
                <button className="btn primary block grand" disabled={nom.trim().length < 2 || code.trim().length < 4}>Demander à entrer</button>
                <p className="help">L’organisateur vous fait entrer depuis la salle d’attente. Vous avez un compte OpenDevOps ? <Link to={`/connexion?suite=/i/${token}`}>Connectez-vous</Link> pour entrer directement.</p>
              </>
            )}
          </>}
        </form>
      </main>
    </div>
  );
}
