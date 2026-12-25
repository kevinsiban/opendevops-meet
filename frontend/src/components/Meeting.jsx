import '@livekit/components-styles';
import { LiveKitRoom, PreJoin, VideoConference, useIsRecording, useParticipants } from '@livekit/components-react';
import { useEffect, useState } from 'react';
import { api } from '../api.js';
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

function ManagerPanel({ roomId }) {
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

  const decide = async (id, d) => {
    await api.post(`/api/rooms/${roomId}/waiting/${id}/${d}`);
    setWaiting((w) => w.filter((x) => x.id !== id));
  };
  const act = async (identity, action, nom) => {
    if (action === 'exclure' && !(await confirm({
      titre: `Exclure ${nom} ?`, message: 'Cette personne quitte immédiatement la réunion. Elle pourra demander à revenir par le lien d’invitation.',
      confirmer: 'Exclure', danger: true,
    }))) return;
    try {
      await api.post(`/api/rooms/${roomId}/participants/${encodeURIComponent(identity)}/${action}`);
      setMsg(action === 'exclure' ? 'Participant exclu.' : 'Micro coupé.');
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
            <button className="btn small primary" onClick={() => decide(w.id, 'admettre')}>Admettre</button>
            <button className="btn small" onClick={() => decide(w.id, 'refuser')}>Refuser</button>
          </span>
        </div>
      ))}
      <h3 style={{ marginTop: 10 }}>Participants <span className="muted">{participants.length}</span></h3>
      {msg && <p className="small" style={{ margin: 0, color: '#FFB27A' }}>{msg}</p>}
      {participants.map((p) => (
        <div key={p.identity} className="item">
          <span>{p.name || p.identity}{p.isLocal && <span className="muted small"> (vous)</span>}</span>
          {!p.isLocal && (
            <span className="acts">
              <button className="btn small" disabled={!p.isMicrophoneEnabled} onClick={() => act(p.identity, 'couper-micro')}>Couper</button>
              <button className="btn small" onClick={() => act(p.identity, 'exclure', p.name || p.identity)}>Exclure</button>
            </span>
          )}
        </div>
      ))}
    </aside>
  );
}

function RecordingControls({ roomId, manage }) {
  const isRecording = useIsRecording();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const toggle = async () => {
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

// Réunion en cours : composants LiveKit (grille, micro, caméra, partage d'écran, discussion).
export function MeetingRoom({ conn, title, roomId, manage, choices, onLeave }) {
  const [panel, setPanel] = useState(manage);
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
      <div className="meeting-bar">
        <div className="title"><Logo height={22} /><b>{title}</b></div>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          <RecordingControls roomId={roomId} manage={manage} />
          {manage && <button className="btn small ghost" onClick={() => setPanel((v) => !v)}>{panel ? 'Masquer la gestion' : 'Gestion'}</button>}
          {manage && <button className="btn small end" onClick={end}>Terminer pour tous</button>}
        </div>
      </div>
      <div className="meeting-body">
        <div className="meeting-stage"><VideoConference /></div>
        {manage && panel && <ManagerPanel roomId={roomId} />}
      </div>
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
