import '@livekit/components-styles';
import { LiveKitRoom, PreJoin, useIsRecording, useParticipantAttributes, useParticipants, useRoomContext } from '@livekit/components-react';
import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { Conference, DrawButton, HandIcon, MeetingContext, RaiseHandButton } from './Conference.jsx';
import { useConfirm } from './Dialog.jsx';
import { Logo } from './Layout.jsx';

// Écran « avant d'entrer » : aperçu caméra, choix des périphériques, nom.
export function DevicePreview({ name, joinLabel, onJoin, micOff, disabled }) {
  return (
    <div className="lk-prejoin-wrap" data-lk-theme="default" style={{ borderRadius: 18, padding: 18, background: '#141518' }}>
      <PreJoin
        defaults={{ username: name || '', videoEnabled: true, audioEnabled: !micOff }}
        userLabel="Votre nom"
        micLabel="Micro"
        camLabel="Caméra"
        joinLabel={joinLabel}
        persistUserChoices
        onValidate={(v) => !disabled && v.username.trim().length >= 2}
        onSubmit={onJoin}
        onError={(e) => console.warn(e)}
      />
    </div>
  );
}

const ICON = {
  micro: <><path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z" /><path d="M19 11a7 7 0 0 1-14 0M12 18v3" /><path d="M3 3l18 18" /></>,
  ecran: <><rect x="2" y="4" width="20" height="13" rx="2" /><path d="M8 21h8M12 17v4" /></>,
  exclure: <><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M17 8l5 5M22 8l-5 5" /></>,
};

function IconAction({ label, onClick, disabled, children, danger, active }) {
  return (
    <button className={`icon-action ${danger ? 'danger' : ''} ${active ? 'active' : ''}`} onClick={onClick} disabled={disabled} aria-label={label} title={label} aria-pressed={active === undefined ? undefined : active}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
    </button>
  );
}

function ParticipantRow({ p, act }) {
  const { attributes } = useParticipantAttributes({ participant: p });
  const raised = Boolean(attributes?.main);
  const nom = p.name || p.identity;
  // 3 = partage d'écran dans la liste des sources autorisées par LiveKit
  const sources = p.permissions?.canPublishSources || [];
  const canShare = sources.length === 0 || sources.includes(3); // liste vide : toutes les sources permises
  return (
    <div className={`item ${raised ? 'raised' : ''}`}>
      <span style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
        {raised && <span className="hand-inline" title="Main levée"><HandIcon size={16} /></span>}
        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{nom}</span>
        {p.isLocal && <span className="muted small">(vous)</span>}
      </span>
      <span className="acts">
        {raised && (
          <button className="icon-action" onClick={() => act(p.identity, 'baisser-main', nom)} aria-label={`Baisser la main de ${nom}`} title="Baisser la main">
            <HandIcon size={16} />
          </button>
        )}
        {!p.isLocal && (
          <IconAction active={canShare} label={canShare ? `Retirer le partage d’écran à ${nom}` : `Autoriser ${nom} à partager son écran`}
            onClick={() => act(p.identity, canShare ? 'retirer-ecran' : 'autoriser-ecran', nom)}>{ICON.ecran}</IconAction>
        )}
        {!p.isLocal && <IconAction label={p.isMicrophoneEnabled ? `Couper le micro de ${nom}` : 'Micro déjà coupé'} disabled={!p.isMicrophoneEnabled} onClick={() => act(p.identity, 'couper-micro', nom)}>{ICON.micro}</IconAction>}
        {!p.isLocal && <IconAction danger label={`Exclure ${nom}`} onClick={() => act(p.identity, 'exclure', nom)}>{ICON.exclure}</IconAction>}
      </span>
    </div>
  );
}

export function ManagerPanel({ roomId }) {
  const participants = useParticipants();
  const confirm = useConfirm();
  const [waiting, setWaiting] = useState([]);
  const [msg, setMsg] = useState('');

  useEffect(() => {
    let stop = false;
    const tick = () => api.get(`/api/rooms/${roomId}/waiting`).then((w) => !stop && setWaiting(w)).catch(() => {});
    tick();
    const t = setInterval(tick, 3000);
    return () => { stop = true; clearInterval(t); };
  }, [roomId]);

  const decide = async (id, d, nom) => {
    const ok = await confirm(d === 'admettre'
      ? { titre: `Faire entrer ${nom} ?`, message: 'Cette personne rejoint la réunion avec son micro et sa caméra.', confirmer: 'Admettre' }
      : { titre: `Refuser ${nom} ?`, message: 'Sa demande est rejetée : elle voit un message de refus et ne peut pas entrer avec cette demande.', confirmer: 'Refuser', danger: true });
    if (!ok) return;
    await api.post(`/api/rooms/${roomId}/waiting/${id}/${d}`);
    setWaiting((w) => w.filter((x) => x.id !== id));
  };
  const act = async (identity, action, nom) => {
    const DIALOGUES = {
      exclure: { titre: `Exclure ${nom} ?`, message: 'Cette personne quitte immédiatement la réunion. Elle pourra demander à revenir par le lien d’invitation.', confirmer: 'Exclure', danger: true },
      'couper-micro': { titre: `Couper le micro de ${nom} ?`, message: 'Son micro est coupé pour tous. Elle pourra le réactiver elle-même si elle doit reprendre la parole.', confirmer: 'Couper le micro' },
      'autoriser-ecran': { titre: `Autoriser ${nom} à partager son écran ?`, message: 'Le bouton de partage d’écran apparaît aussitôt dans sa barre d’outils. Vous pourrez retirer cette autorisation à tout moment.', confirmer: 'Autoriser le partage' },
      'retirer-ecran': { titre: `Retirer le partage d’écran à ${nom} ?`, message: 'S’il partage son écran en ce moment, le partage s’arrête immédiatement.', confirmer: 'Retirer le partage', danger: true },
      'baisser-main': { titre: `Baisser la main de ${nom} ?`, message: 'L’icône de main levée disparaît de sa vignette et de la liste des participants.', confirmer: 'Baisser la main' },
    };
    if (!(await confirm(DIALOGUES[action]))) return;
    try {
      await api.post(`/api/rooms/${roomId}/participants/${encodeURIComponent(identity)}/${action}`);
      setMsg({ exclure: 'Participant exclu.', 'couper-micro': 'Micro coupé.', 'baisser-main': 'Main baissée.', 'autoriser-ecran': 'Partage d’écran autorisé.', 'retirer-ecran': 'Partage d’écran retiré.' }[action]);
    } catch (e) { setMsg(e.message); }
    setTimeout(() => setMsg(''), 2500);
  };

  return (
    <aside className="meeting-panel" aria-label="Gestion de la réunion">
      <h3>Salle d’attente <span className="muted">{waiting.length}</span></h3>
      {waiting.length === 0 && <p className="muted small" style={{ margin: 0 }}>Personne n’attend.</p>}
      {waiting.map((w) => (
        <div key={w.id} className="item">
          <span>{w.nom}<span className="muted small" style={{ display: 'block' }}>invité externe</span></span>
          <span className="acts">
            <button className="btn small primary" onClick={() => decide(w.id, 'admettre', w.nom)}>Admettre</button>
            <button className="btn small" onClick={() => decide(w.id, 'refuser', w.nom)}>Refuser</button>
          </span>
        </div>
      ))}
      <h3 style={{ marginTop: 10 }}>Participants <span className="muted">{participants.length}</span></h3>
      {msg && <p className="small" style={{ margin: 0, color: '#FFB27A' }}>{msg}</p>}
      {[...participants].sort((a, b) => Number(b.attributes?.main || 0) - Number(a.attributes?.main || 0) || 0).map((p) => (
        <ParticipantRow key={p.identity} p={p} act={act} />
      ))}
    </aside>
  );
}

function RecordingControls({ roomId, manage }) {
  const isRecording = useIsRecording();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const confirm = useConfirm();
  const toggle = async () => {
    const ok = await confirm(isRecording
      ? { titre: 'Arrêter l’enregistrement ?', message: 'Le fichier sera disponible dans l’historique, téléchargeable pendant 7 jours puis supprimé.', confirmer: 'Arrêter' }
      : { titre: 'Enregistrer la réunion ?', message: 'Tous les participants verront l’indicateur « Enregistrement en cours ». Le fichier sera téléchargeable par l’organisateur et les administrateurs pendant 7 jours.', confirmer: 'Démarrer l’enregistrement' });
    if (!ok) return;
    setBusy(true); setErr('');
    try { await api.post(`/api/rooms/${roomId}/recording/${isRecording ? 'stop' : 'start'}`); } catch (e) { setErr(e.message); }
    setTimeout(() => setBusy(false), 2500);
  };
  return (
    <>
      {isRecording && <span className="badge rec" title="Cette réunion est enregistrée">Enregistrement en cours</span>}
      {err && <span className="small" style={{ color: '#FF8A80' }}>{err}</span>}
      {manage && <button className="btn small ghost" disabled={busy} onClick={toggle}>{isRecording ? 'Arrêter l’enregistrement' : 'Enregistrer'}</button>}
    </>
  );
}

function LeaveButton() {
  const room = useRoomContext();
  const confirm = useConfirm();
  const leave = async () => {
    if (await confirm({ titre: 'Quitter la réunion ?', message: 'Vous pourrez la rejoindre de nouveau tant qu’elle est en cours.', confirmer: 'Quitter' })) room.disconnect();
  };
  return <button className="btn small ghost" onClick={leave}>Quitter</button>;
}

// Réunion en cours : composants LiveKit (grille, micro, caméra, partage d'écran, discussion).
export function MeetingRoom({ conn, title, roomId, manage, choices, onLeave, badge }) {
  const [panel, setPanel] = useState(manage);
  const [drawMode, setDrawMode] = useState(false);
  const confirm = useConfirm();
  const end = async () => {
    const ok = await confirm({
      titre: 'Terminer la réunion pour tous ?',
      message: 'Tous les participants seront déconnectés. Si un enregistrement est en cours, il sera arrêté et disponible 7 jours au téléchargement.',
      confirmer: 'Terminer la réunion', danger: true,
    });
    if (!ok) return;
    await api.post(`/api/rooms/${roomId}/end`).catch(() => {});
    onLeave();
  };
  return (
    <LiveKitRoom
      serverUrl={conn.url}
      token={conn.token}
      connect
      video={choices.videoEnabled ? { deviceId: choices.videoDeviceId } : false}
      audio={choices.audioEnabled ? { deviceId: choices.audioDeviceId } : false}
      onDisconnected={onLeave}
      data-lk-theme="default"
      className="meeting"
      style={{ height: '100vh' }}
    >
      <MeetingContext.Provider value={{ token: conn.token, drawMode, setDrawMode }}>
      <div className="meeting-bar">
        <div className="title"><Logo height={22} /><b>{title}</b>{badge && <span className="role-badge">{badge}</span>}</div>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          <RecordingControls roomId={roomId} manage={manage} />
          <DrawButton />
          <RaiseHandButton />
          <LeaveButton />
          {manage && <button className="btn small ghost" onClick={() => setPanel((v) => !v)}>{panel ? 'Masquer la gestion' : 'Gestion'}</button>}
          {manage && <button className="btn small end" onClick={end}>Terminer pour tous</button>}
        </div>
      </div>
      <div className="meeting-body">
        <div className="meeting-stage"><Conference /></div>
        {manage && panel && <ManagerPanel roomId={roomId} />}
      </div>
      </MeetingContext.Provider>
    </LiveKitRoom>
  );
}

export function Ended({ text = 'Vous avez quitté la réunion.', children }) {
  return (
    <div className="prejoin-page">
      <header className="topbar"><Logo /></header>
      <div className="waiting" style={{ marginTop: 80 }}>
        <h1 style={{ fontSize: 26 }}>{text}</h1>
        {children}
      </div>
    </div>
  );
}
