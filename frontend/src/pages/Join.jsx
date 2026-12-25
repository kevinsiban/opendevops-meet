import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api, fmt } from '../api.js';
import { useAuth } from '../auth.jsx';
import { Logo } from '../components/Layout.jsx';
import { useConfirm } from '../components/Dialog.jsx';
import { DevicePreview, Ended, MeetingRoom } from '../components/Meeting.jsx';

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
  const [left, setLeft] = useState(false);
  const timer = useRef(null);
  const confirm = useConfirm();

  useEffect(() => {
    api.get(`/api/rooms/${id}`).then(setRoom).catch((e) => setErr(e.message));
    return () => clearInterval(timer.current);
  }, [id]);

  const enter = async (c) => {
    if (room.peut_gerer && room.statut !== 'en_cours' && !(await confirm({
      titre: `Démarrer « ${room.nom} » ?`,
      message: `La réunion s’ouvre maintenant : ${room.nb_invites ? 'les invités pourront entrer, les externes après votre accord en salle d’attente.' : 'les participants pourront entrer.'}`,
      confirmer: 'Démarrer la réunion',
    }))) return;
    setErr(''); setChoices(c);
    const path = room.peut_gerer ? 'start' : 'join';
    try {
      setConn(await api.post(`/api/rooms/${id}/${path}`));
      setWaitStart(false);
      clearInterval(timer.current);
    } catch (e) {
      if (e.status === 409 && !room.peut_gerer) {
        // pas encore démarrée : on réessaie toutes les 5 secondes
        setWaitStart(true);
        clearInterval(timer.current);
        timer.current = setInterval(async () => {
          try { setConn(await api.post(`/api/rooms/${id}/join`)); setWaitStart(false); clearInterval(timer.current); } catch { /* attendre */ }
        }, 5000);
      } else setErr(e.message);
    }
  };

  if (left) return <Ended><Link className="btn primary" to="/">Retour à mes salons</Link></Ended>;
  if (conn && choices) {
    const badge = !room.peut_gerer ? null
      : room.organisateur.id === user.id ? 'Vous êtes organisateur de la réunion'
        : 'Vous gérez cette réunion en tant qu’administrateur';
    return <MeetingRoom conn={conn} title={room.nom} roomId={room.id} manage={room.peut_gerer} choices={choices} onLeave={() => setLeft(true)} badge={badge} />;
  }
  return (
    <div className="prejoin-page">
      <header className="topbar"><Logo /><button className="btn small" onClick={() => nav('/')}>Mes salons</button></header>
      <div className="prejoin">
        {room ? <DevicePreview name={user.nom} micOff={room.micros_coupes} disabled={waitStart}
          joinLabel={room.peut_gerer ? (room.statut === 'en_cours' ? 'Rejoindre la réunion' : 'Démarrer la réunion') : 'Rejoindre la réunion'} onJoin={enter} />
          : <div className="waiting"><div className="spinner" /></div>}
        <div className="info">
          {err && <div className="error" role="alert">{err}</div>}
          {room && <>
            <span className="eyebrow">{room.peut_gerer ? 'Vous organisez' : 'Invitation'}</span>
            <h1>{room.nom}</h1>
            <p className="muted" style={{ margin: 0 }}>Organisé par {room.organisateur.nom}{room.debut ? ` · ${fmt.date(room.debut)}` : ''}</p>
            {room.description && <p style={{ margin: 0, lineHeight: 1.5 }}>{room.description}</p>}
            {waitStart && <div className="notice">La réunion n’a pas encore commencé. Vous entrerez automatiquement dès que l’organisateur l’aura démarrée.</div>}
            {room.peut_gerer && (
              <div className="card" style={{ gap: 8 }}>
                <span className="small muted">Lien pour les invités externes</span>
                <span className="readonly">{room.lien}</span>
                <span className="small muted">Code d’accès : <b style={{ color: '#1C1D21' }}>{room.code_acces}</b></span>
              </div>
            )}
          </>}
        </div>
      </div>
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
  const [state, setState] = useState('form'); // form | attente | reunion | refuse | fini
  const [conn, setConn] = useState(null);
  const [choices, setChoices] = useState(null);
  const poll = useRef(null);

  useEffect(() => {
    api.get(`/api/invitation/${token}`).then((i) => {
      if (i.compte) nav(`/reunion/${i.compte.room_id}`, { replace: true });
      else setInfo(i);
    }).catch((e) => setErr(e.message));
    return () => clearInterval(poll.current);
  }, [token, nav]);

  const handle = (r) => {
    if (r.statut === 'admis') { clearInterval(poll.current); setConn(r); setState('reunion'); }
    else if (r.statut === 'refuse') { clearInterval(poll.current); setState('refuse'); }
    else setState('attente');
  };

  const ask = async (c) => {
    setErr(''); setChoices(c);
    try {
      const r = await api.post(`/api/invitation/${token}/demande`, { nom: c.username.trim(), code });
      handle(r);
      if (r.statut === 'attente') {
        poll.current = setInterval(async () => {
          try { handle(await api.get(`/api/invitation/${token}/demande/${r.ticket}`)); } catch { /* réessayer */ }
        }, 2500);
      }
    } catch (e) { setErr(e.message); }
  };

  if (state === 'reunion') return <MeetingRoom conn={conn} title={info.nom} manage={false} choices={choices} onLeave={() => setState('fini')} />;
  if (state === 'fini') return <Ended />;
  if (state === 'refuse') return <Ended text="L’organisateur n’a pas accepté votre demande." />;

  return (
    <div className="prejoin-page">
      <header className="topbar"><Logo /></header>
      <div className="prejoin">
        {info ? <DevicePreview micOff joinLabel="Rejoindre la réunion" onJoin={ask} disabled={state === 'attente' || code.trim().length < 4} />
          : <div className="waiting">{!err && <div className="spinner" />}</div>}
        <div className="info">
          {err && <div className="error" role="alert">{err}</div>}
          {info && <>
            <span className="eyebrow">Invitation</span>
            <h1>{info.nom}</h1>
            <p className="muted" style={{ margin: 0 }}>Organisé par {info.organisateur}{info.debut ? ` · ${fmt.date(info.debut)}` : ''}{info.demarre ? ` · ${info.nb_presents} personne${info.nb_presents > 1 ? 's' : ''} dans la salle` : ''}</p>
            {state === 'attente' ? (
              <div className="card waiting"><div className="spinner" /><b>Vous êtes en salle d’attente</b><span className="muted">L’organisateur va vous faire entrer.</span></div>
            ) : (
              <>
                <label className="field">Code d’accès (reçu par e-mail)
                  <input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
                </label>
                <p className="help" style={{ margin: 0 }}>
                  Indiquez votre nom à gauche, puis « Rejoindre ». {info.demarre ? '' : 'La réunion n’a pas encore commencé : réessayez quand l’organisateur l’aura démarrée.'} Le son et la vidéo ne passent que par les serveurs d’OpenDevOps.
                </p>
              </>
            )}
          </>}
        </div>
      </div>
    </div>
  );
}
