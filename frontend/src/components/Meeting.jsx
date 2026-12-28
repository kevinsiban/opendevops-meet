import '@livekit/components-styles';
import {
  LiveKitRoom, useIsRecording, useLocalParticipantPermissions, useMediaDevices, useParticipantAttributes, useParticipants,
  usePersistentUserChoices, usePreviewTracks, useRoomContext, useTrackToggle,
} from '@livekit/components-react';
import { DisconnectReason, Track } from 'livekit-client';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, fmt } from '../api.js';
import { Chat, Conference, HandIcon, MeetingContext, useDessin, useMainLevee } from './Conference.jsx';
import { useConfirm } from './Dialog.jsx';
import { Marque } from './Layout.jsx';

// Écran « avant d'entrer » : aperçu de la caméra, micro et caméra, choix des appareils.
export function useAppareils({ micOff = false } = {}) {
  const { userChoices, saveAudioInputEnabled, saveVideoInputEnabled, saveAudioInputDeviceId, saveVideoInputDeviceId } =
    usePersistentUserChoices({ defaults: { audioEnabled: !micOff, videoEnabled: true } });
  const [audioEnabled, setAudio] = useState(micOff ? false : userChoices.audioEnabled);
  const [videoEnabled, setVideo] = useState(userChoices.videoEnabled);
  const [audioDeviceId, setAudioId] = useState(userChoices.audioDeviceId || '');
  const [videoDeviceId, setVideoId] = useState(userChoices.videoDeviceId || '');
  const [sortie, setSortie] = useState(() => { try { return localStorage.getItem('meet.sortie') || ''; } catch { return ''; } });
  const [erreur, setErreur] = useState('');
  const options = useMemo(() => ({
    audio: audioEnabled ? { deviceId: audioDeviceId || undefined } : false,
    video: videoEnabled ? { deviceId: videoDeviceId || undefined } : false,
  }), [audioEnabled, videoEnabled, audioDeviceId, videoDeviceId]);
  // le rappel d'erreur doit rester le même d'un rendu à l'autre : sinon LiveKit recrée les pistes en boucle
  const surErreur = useCallback((e) => setErreur(e.message || 'Caméra ou micro inaccessible.'), []);
  const pistes = usePreviewTracks(options, surErreur);
  const video = pistes?.find((t) => t.kind === Track.Kind.Video);
  return {
    audioEnabled, videoEnabled, audioDeviceId, videoDeviceId, sortie, erreur, video,
    basculerMicro: () => { setAudio((v) => { saveAudioInputEnabled(!v); return !v; }); },
    basculerCamera: () => { setVideo((v) => { saveVideoInputEnabled(!v); return !v; }); },
    choisirMicro: (id) => { setAudioId(id); saveAudioInputDeviceId(id); },
    choisirCamera: (id) => { setVideoId(id); saveVideoInputDeviceId(id); },
    choisirSortie: (id) => { setSortie(id); try { localStorage.setItem('meet.sortie', id); } catch { /* stockage indisponible */ } },
    choix: (username) => ({ username, audioEnabled, videoEnabled, audioDeviceId, videoDeviceId, sortie }),
  };
}

const IC = {
  micro: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM19 11a7 7 0 0 1-14 0M12 18v3',
  camera: 'M3 6h12v12H3zM15 10l6-3v10l-6-3',
};
export function Pictogramme({ d, barre, taille = 22 }) {
  return (
    <svg aria-hidden="true" width={taille} height={taille} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />{barre && <path d="M3 3l18 18" />}
    </svg>
  );
}

function ListeAppareils({ kind, label, value, onChange }) {
  const appareils = useMediaDevices({ kind });
  return (
    <label className="appareil">{label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {appareils.length === 0 && <option value="">Par défaut</option>}
        {appareils.map((d) => <option key={d.deviceId} value={d.deviceId}>{d.label || 'Appareil sans nom'}</option>)}
      </select>
    </label>
  );
}

export function Apercu({ app, nom }) {
  const ref = useRef(null);
  const [reglages, setReglages] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (app.video && el) { app.video.attach(el); return () => { app.video.detach(el); }; }
    return undefined;
  }, [app.video]);
  const initiales = (nom || '').split(/\s+/).filter(Boolean).slice(0, 2).map((m) => m[0]).join('').toUpperCase() || '?';
  return (
    <section className="apercu" aria-label="Aperçu de votre caméra">
      <div className="apercu-video">
        {app.videoEnabled && app.video
          ? <video ref={ref} muted playsInline autoPlay />
          : <span className="apercu-avatar" aria-hidden="true">{initiales}</span>}
        {!app.videoEnabled && <span className="apercu-etat">Caméra coupée</span>}
        <div className="apercu-boutons">
          <button type="button" className={`rond ${app.audioEnabled ? '' : 'coupe'}`} onClick={app.basculerMicro}
            aria-label={app.audioEnabled ? 'Couper le micro' : 'Activer le micro'} aria-pressed={!app.audioEnabled}>
            <Pictogramme d={IC.micro} barre={!app.audioEnabled} />
          </button>
          <button type="button" className={`rond ${app.videoEnabled ? '' : 'coupe'}`} onClick={app.basculerCamera}
            aria-label={app.videoEnabled ? 'Couper la caméra' : 'Activer la caméra'} aria-pressed={!app.videoEnabled}>
            <Pictogramme d={IC.camera} barre={!app.videoEnabled} />
          </button>
        </div>
      </div>
      {app.erreur && <div className="error" role="alert">{app.erreur} Vérifiez l’autorisation du navigateur.</div>}
      <button type="button" className="lien-appareils" aria-expanded={reglages} onClick={() => setReglages((v) => !v)}>Choisir micro et caméra</button>
      <div className={`appareils ${reglages ? 'ouvert' : ''}`}>
        <ListeAppareils kind="audioinput" label="Micro" value={app.audioDeviceId} onChange={app.choisirMicro} />
        <ListeAppareils kind="videoinput" label="Caméra" value={app.videoDeviceId} onChange={app.choisirCamera} />
        <ListeAppareils kind="audiooutput" label="Haut-parleur" value={app.sortie} onChange={app.choisirSortie} />
      </div>
    </section>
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

// --- Salle d'attente et participants (panneau de droite) --------------------------------------

function useAttente(roomId, actif) {
  const [waiting, setWaiting] = useState([]);
  useEffect(() => {
    if (!actif) return undefined;
    let stop = false;
    const tick = () => api.get(`/api/rooms/${roomId}/waiting`).then((w) => !stop && setWaiting(w)).catch(() => {});
    tick();
    const t = setInterval(tick, 3000);
    return () => { stop = true; clearInterval(t); };
  }, [roomId, actif]);
  return [waiting, setWaiting];
}

function ListeAttente({ roomId, waiting, setWaiting }) {
  const confirm = useConfirm();
  const decide = async (id, d, nom) => {
    const ok = await confirm(d === 'admettre'
      ? { titre: `Faire entrer ${nom} ?`, message: 'Cette personne rejoint la réunion avec son micro et sa caméra.', confirmer: 'Admettre' }
      : { titre: `Refuser ${nom} ?`, message: 'Sa demande est rejetée : elle voit un message de refus et ne peut pas entrer avec cette demande.', confirmer: 'Refuser', danger: true });
    if (!ok) return;
    await api.post(`/api/rooms/${roomId}/waiting/${id}/${d}`);
    setWaiting((w) => w.filter((x) => x.id !== id));
  };
  return (
    <div className="panneau-liste" role="tabpanel" aria-label="Salle d’attente">
      {waiting.length === 0 && <p className="muted small">Personne n’attend.</p>}
      {waiting.map((w) => (
        <div key={w.id} className="item">
          <span>{w.nom}<span className="muted small" style={{ display: 'block' }}>invité externe</span></span>
          <span className="acts">
            <button className="btn small primary" onClick={() => decide(w.id, 'admettre', w.nom)}>Admettre</button>
            <button className="btn small" onClick={() => decide(w.id, 'refuser', w.nom)}>Refuser</button>
          </span>
        </div>
      ))}
    </div>
  );
}

function ListeParticipants({ roomId, manage }) {
  const participants = useParticipants();
  const confirm = useConfirm();
  const [msg, setMsg] = useState('');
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
  const tries = [...participants].sort((a, b) => Number(b.attributes?.main || 0) - Number(a.attributes?.main || 0) || 0);
  return (
    <div className="panneau-liste" role="tabpanel" aria-label="Participants">
      {msg && <p className="small" style={{ margin: 0, color: '#FFB27A' }}>{msg}</p>}
      {tries.map((p) => (manage
        ? <ParticipantRow key={p.identity} p={p} act={act} />
        : <div key={p.identity} className="item"><span>{p.name || p.identity}{p.isLocal && <span className="muted small"> (vous)</span>}</span></div>))}
    </div>
  );
}

function Panneau({ roomId, manage, onglet, setOnglet, waiting, setWaiting, onUnread, onFermer }) {
  const participants = useParticipants();
  return (
    <aside className="meeting-panel" aria-label="Discussion et participants">
      <div className="panneau-onglets" role="tablist">
        <button role="tab" aria-selected={onglet === 'discussion'} onClick={() => setOnglet('discussion')}>Discussion</button>
        <button role="tab" aria-selected={onglet === 'participants'} onClick={() => setOnglet('participants')}>Participants · {participants.length}</button>
        {manage && <button role="tab" aria-selected={onglet === 'attente'} onClick={() => setOnglet('attente')}>Attente · {waiting.length}</button>}
        <button className="panneau-fermer" aria-label="Fermer le panneau" onClick={onFermer}>×</button>
      </div>
      <Chat visible={onglet === 'discussion'} onUnread={onUnread} />
      {onglet === 'participants' && <ListeParticipants roomId={roomId} manage={manage} />}
      {manage && onglet === 'attente' && <ListeAttente roomId={roomId} waiting={waiting} setWaiting={setWaiting} />}
    </aside>
  );
}

// --- Barre du haut et commandes ---------------------------------------------------------------

function Chrono({ depuis }) {
  const [, set] = useState(0);
  useEffect(() => { const t = setInterval(() => set((x) => x + 1), 1000); return () => clearInterval(t); }, []);
  const s = Math.max(0, Math.floor((Date.now() - depuis) / 1000));
  const p = (n) => String(n).padStart(2, '0');
  return <span className="chrono">{p(Math.floor(s / 3600))}:{p(Math.floor(s / 60) % 60)}:{p(s % 60)}</span>;
}

function useEnregistrement(roomId) {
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
  return { isRecording, busy, err, toggle };
}

const P = {
  micro: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM19 11a7 7 0 0 1-14 0M12 18v3',
  camera: 'M3 6h12v12H3zM15 10l6-3v10l-6-3',
  ecran: 'M3 4h18v12H3zM8 20h8M12 16v4',
  discussion: 'M21 12a8 8 0 0 1-11.5 7.2L4 20l1-4.5A8 8 0 1 1 21 12z',
  dessin: 'M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z',
  rec: 'M12 12m-4 0a4 4 0 1 0 8 0a4 4 0 1 0-8 0M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z',
  participants: 'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21v-1a6 6 0 0 1 12 0v1M16 3.5a4 4 0 0 1 0 7M22 21v-1a6 6 0 0 0-4-5.6',
};

function Rond({ label, actif, coupe, onClick, d, barre, badge, children, disabled }) {
  return (
    <button type="button" className={`rond ${actif ? 'actif' : ''} ${coupe ? 'coupe' : ''}`} onClick={onClick} disabled={disabled}
      aria-label={label} title={label} aria-pressed={actif || coupe ? true : undefined}>
      {children || <Pictogramme d={d} barre={barre} />}
      {badge ? <span className="rond-badge">{badge}</span> : null}
    </button>
  );
}

function BascMedia({ source, label, d }) {
  const { buttonProps, enabled } = useTrackToggle({ source });
  return (
    <Rond label={enabled ? `Couper ${label}` : `Activer ${label}`} coupe={!enabled} d={d} barre={!enabled}
      onClick={buttonProps.onClick} disabled={buttonProps.disabled} />
  );
}

function BoutonEcran() {
  const { buttonProps, enabled } = useTrackToggle({ source: Track.Source.ScreenShare, captureOptions: { audio: true, selfBrowserSurface: 'include' } });
  const perms = useLocalParticipantPermissions();
  const sources = perms?.canPublishSources || [];
  if (sources.length && !sources.includes(3)) return null;
  return <Rond label={enabled ? 'Arrêter le partage d’écran' : 'Partager l’écran'} actif={enabled} d={P.ecran} onClick={buttonProps.onClick} disabled={buttonProps.disabled} />;
}

function Commandes({ roomId, manage, onglet, ouvrir, nonLus, quitter, terminer }) {
  const participants = useParticipants();
  const main = useMainLevee();
  const dessin = useDessin();
  const rec = useEnregistrement(roomId);
  const [plus, setPlus] = useState(false);
  const ecran = useTrackToggle({ source: Track.Source.ScreenShare, captureOptions: { audio: true, selfBrowserSurface: 'include' } });
  return (
    <footer className="meeting-controls">
      <div className="ctrl-gauche">{participants.length} participant{participants.length > 1 ? 's' : ''}</div>
      <div className="ctrl-centre">
        <BascMedia source={Track.Source.Microphone} label="le micro" d={P.micro} />
        <BascMedia source={Track.Source.Camera} label="la caméra" d={P.camera} />
        <span className="ctrl-large"><BoutonEcran /></span>
        <span className="ctrl-large"><Rond label={main.raised ? 'Baisser la main' : 'Lever la main'} actif={main.raised} onClick={main.toggle}><HandIcon size={22} /></Rond></span>
        {dessin.visible && <span className="ctrl-large"><Rond label={dessin.drawMode ? 'Terminer le dessin' : 'Dessiner sur le partage'} actif={dessin.drawMode} d={P.dessin} onClick={dessin.toggle} /></span>}
        <Rond label="Discussion" actif={onglet === 'discussion'} d={P.discussion} onClick={() => ouvrir('discussion')} badge={nonLus} />
        <span className="ctrl-mobile plus-wrap">
          <Rond label="Plus d’actions" actif={plus} onClick={() => setPlus((v) => !v)}>
            <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="2" /><circle cx="12" cy="12" r="2" /><circle cx="19" cy="12" r="2" /></svg>
          </Rond>
          {plus && (
            <span className="plus-menu sombre" role="menu">
              <button role="menuitem" onClick={() => { ecran.buttonProps.onClick?.(); setPlus(false); }}>{ecran.enabled ? 'Arrêter le partage d’écran' : 'Partager l’écran'}</button>
              <button role="menuitem" onClick={() => { main.toggle(); setPlus(false); }}>{main.raised ? 'Baisser la main' : 'Lever la main'}</button>
              {dessin.visible && <button role="menuitem" onClick={() => { dessin.toggle(); setPlus(false); }}>{dessin.drawMode ? 'Terminer le dessin' : 'Dessiner sur le partage'}</button>}
              <button role="menuitem" onClick={() => { ouvrir('participants'); setPlus(false); }}>Participants · {participants.length}</button>
              {manage && <button role="menuitem" disabled={rec.busy} onClick={() => { rec.toggle(); setPlus(false); }}>{rec.isRecording ? 'Arrêter l’enregistrement' : 'Enregistrer la réunion'}</button>}
              {manage && <button role="menuitem" className="danger" onClick={() => { terminer(); setPlus(false); }}>Terminer pour tous</button>}
            </span>
          )}
        </span>
        <span className="ctrl-mobile"><Rond label="Quitter la réunion" onClick={quitter}>
          <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M3 15c5-5 13-5 18 0l-2.5 2.5-3.5-2v-3a10 10 0 0 0-6 0v3l-3.5 2z" /></svg>
        </Rond></span>
      </div>
      <div className="ctrl-droite">
        {rec.err && <span className="small" style={{ color: '#FF8A80' }}>{rec.err}</span>}
        {manage && <button className="btn pilule" disabled={rec.busy} onClick={rec.toggle}>{rec.isRecording ? 'Arrêter l’enregistrement' : 'Enregistrer'}</button>}
        <button className="btn pilule" onClick={quitter}>Quitter</button>
        {manage && <button className="btn pilule rouge" onClick={terminer}><span className="txt-long">Terminer pour tous</span><span className="txt-court">Terminer</span></button>}
      </div>
    </footer>
  );
}

function Entete({ title, badge, depuis, manage, waiting, ouvrirAttente }) {
  const isRecording = useIsRecording();
  return (
    <div className="meeting-bar">
      <b className="titre">{title}</b>
      <Chrono depuis={depuis} />
      {isRecording && <span className="badge rec" title="Cette réunion est enregistrée"><span className="txt-long">Enregistrement en cours</span><span className="txt-court">Enregistré</span></span>}
      {badge && <span className="role-badge">{badge}</span>}
      {manage && waiting.length > 0 && (
        <button className="pilule-attente" onClick={ouvrirAttente}>
          <span className="txt-long">{waiting.length} personne{waiting.length > 1 ? 's' : ''} en salle d’attente</span>
          <span className="txt-court">{waiting.length} en attente</span>
        </button>
      )}
    </div>
  );
}

// Suivi des participants pour le résumé de fin
function Suivi({ stats }) {
  const participants = useParticipants();
  const isRecording = useIsRecording();
  useEffect(() => {
    participants.forEach((p) => stats.current.vus.add(p.identity));
    stats.current.presents = participants.length;
    stats.current.enregistrement = stats.current.enregistrement || isRecording;
  }, [participants, isRecording, stats]);
  return null;
}

// Réunion en cours
export function MeetingRoom({ conn, title, roomId, manage, choices, onLeave, badge, depuis, connecter = true }) {
  const [drawMode, setDrawMode] = useState(false);
  const [onglet, setOnglet] = useState(null);
  const [nonLus, setNonLus] = useState(0);
  const debut = useMemo(() => (depuis ? new Date(depuis).getTime() : Date.now()), [depuis]);
  const arrivee = useRef(Date.now());
  const stats = useRef({ vus: new Set(), fichiers: 0, presents: 0, enregistrement: false });
  const parMoi = useRef(false);
  const [waiting, setWaiting] = useAttente(roomId, manage);
  const confirm = useConfirm();
  const resume = (raison) => ({
    raison, duree_min: Math.round((Date.now() - debut) / 60000), presence_min: Math.round((Date.now() - arrivee.current) / 60000),
    participants: stats.current.vus.size, fichiers: stats.current.fichiers, enregistrement: stats.current.enregistrement,
  });
  const terminer = async () => {
    const ok = await confirm({
      titre: 'Terminer la réunion pour tous ?',
      message: 'Tous les participants seront déconnectés. Si un enregistrement est en cours, il sera arrêté et disponible 7 jours au téléchargement.',
      confirmer: 'Terminer la réunion', danger: true,
    });
    if (!ok) return;
    parMoi.current = true;
    await api.post(`/api/rooms/${roomId}/end`).catch(() => {});
    onLeave(resume('terminee_par_moi'));
  };
  const quitter = async (room) => {
    if (await confirm({ titre: 'Quitter la réunion ?', message: 'Vous pourrez la rejoindre de nouveau tant qu’elle est en cours.', confirmer: 'Quitter' })) room.disconnect();
  };
  const ouvrir = (o) => setOnglet((x) => (x === o ? null : o));
  return (
    <LiveKitRoom
      serverUrl={conn.url}
      token={conn.token}
      connect={connecter}
      video={choices.videoEnabled ? { deviceId: choices.videoDeviceId || undefined } : false}
      audio={choices.audioEnabled ? { deviceId: choices.audioDeviceId || undefined } : false}
      options={choices.sortie ? { audioOutput: { deviceId: choices.sortie } } : undefined}
      onDisconnected={(reason) => {
        if (parMoi.current) return;
        const finie = reason === DisconnectReason.ROOM_DELETED || reason === DisconnectReason.ROOM_CLOSED;
        onLeave(resume(finie ? 'terminee' : reason === DisconnectReason.PARTICIPANT_REMOVED ? 'exclu' : 'quitte'));
      }}
      data-lk-theme="default"
      className="meeting"
    >
      <MeetingContext.Provider value={{ token: conn.token, drawMode, setDrawMode, stats }}>
        <Suivi stats={stats} />
        <Entete title={title} badge={badge} depuis={debut} manage={manage} waiting={waiting} ouvrirAttente={() => setOnglet('attente')} />
        <div className="meeting-body">
          <div className="meeting-stage"><Conference /></div>
          <div className={`panneau-wrap ${onglet ? 'ouvert' : ''}`}>
            <Panneau roomId={roomId} manage={manage} onglet={onglet || 'cache'} setOnglet={setOnglet} waiting={waiting} setWaiting={setWaiting}
              onUnread={setNonLus} onFermer={() => setOnglet(null)} />
          </div>
        </div>
        <QuitterContexte>{(room) => (
          <Commandes roomId={roomId} manage={manage} onglet={onglet} ouvrir={ouvrir} nonLus={nonLus}
            quitter={() => quitter(room)} terminer={terminer} />
        )}</QuitterContexte>
      </MeetingContext.Provider>
    </LiveKitRoom>
  );
}

function QuitterContexte({ children }) {
  const room = useRoomContext();
  return children(room);
}

// --- Fin de réunion ---------------------------------------------------------------------------

function Coche({ quitte }) {
  return quitte
    ? <span className="fin-picto neutre" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#424242" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4M10 17l5-5-5-5M15 12H3" /></svg></span>
    : <span className="fin-picto" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#2F6A17" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12l5 5L20 7" /></svg></span>;
}

export function Fin({ info, room, titre, organisateur, invite, rejoindre, actions, programmer }) {
  const raison = info?.raison || 'quitte';
  const duree = (m) => fmt.duree(Math.max(1, m || 0));
  let contenu;
  if (raison === 'refuse') {
    contenu = (<><div className="fin-tete"><Coche quitte /><div><h1>Demande non acceptée</h1><p>L’organisateur n’a pas accepté votre demande pour « {titre} ».</p></div></div></>);
  } else if (raison === 'terminee_par_moi') {
    contenu = (
      <>
        <div className="fin-tete"><Coche /><div><h1>La réunion est terminée</h1><p>Vous avez terminé « {titre} » pour tous les participants. Le lien et le code d’accès ne permettent plus d’entrer.</p></div></div>
        <div className="fin-chiffres">
          <div><span>Durée</span><b>{duree(info.duree_min)}</b></div>
          <div><span>Participants</span><b>{info.participants}</b></div>
          <div><span>Fichiers partagés</span><b>{info.fichiers}</b></div>
        </div>
        {info.enregistrement && (
          <div className="fin-rec"><span aria-hidden="true" /><span>L’enregistrement est en préparation. Il sera dans l’historique dans quelques minutes, téléchargeable pendant 7 jours.</span></div>
        )}
      </>
    );
  } else if (raison === 'terminee') {
    contenu = (
      <div className="fin-centre">
        <Coche />
        <h1>La réunion est terminée</h1>
        <p>L’organisateur a terminé « {titre} ». Merci d’avoir participé.</p>
        <div className="fin-lignes">
          {(organisateur || room?.organisateur?.nom) && <div><span>Organisée par</span><b>{organisateur || room.organisateur.nom}</b></div>}
          <div><span>Votre présence</span><b>{duree(info.presence_min)}</b></div>
        </div>
      </div>
    );
  } else {
    const enCours = room ? room.statut === 'en_cours' : Boolean(rejoindre);
    contenu = (
      <>
        <div className="fin-tete"><Coche quitte /><div>
          <h1>{raison === 'exclu' ? 'Vous avez été retiré de la réunion' : 'Vous avez quitté la réunion'}</h1>
          <p>« {titre} » {enCours ? 'continue sans vous. Vous pouvez la rejoindre de nouveau tant qu’elle est en cours.' : 'est terminée.'}</p>
        </div></div>
        {enCours && room?.en_cours_depuis && (
          <div className="etat-reunion"><span aria-hidden="true" />Réunion en cours {fmt.ecoule(room.en_cours_depuis)}{room.nb_presents ? ` · ${room.nb_presents} participant${room.nb_presents > 1 ? 's' : ''}` : ''}</div>
        )}
        <p className="fin-note">Vous y êtes resté {duree(info.presence_min)}. Les fichiers partagés restent dans la discussion tant que la réunion est en cours.</p>
      </>
    );
  }
  const centre = raison === 'terminee';
  return (
    <div className="prejoin-page">
      <header className="topbar simple"><Marque /></header>
      <main className={`fin ${centre ? 'centre' : ''}`}>
        <section className="fin-carte">
          {contenu}
          {(actions || rejoindre || programmer) && raison !== 'refuse' && (
            <div className="fin-actions">
              {raison === 'terminee_par_moi' && programmer && <button className="btn grand" onClick={programmer}>Programmer la prochaine</button>}
              {raison === 'terminee_par_moi' ? actions && <span className="primaire">{actions}</span> : actions}
              {raison !== 'terminee' && raison !== 'terminee_par_moi' && rejoindre && <button className="btn vert grand" onClick={rejoindre}>Rejoindre à nouveau</button>}
            </div>
          )}
        </section>
        {invite && (raison === 'terminee' || raison === 'refuse') && <p className="fin-pied">Vous pouvez fermer cette page. Pour une prochaine réunion, ouvrez le nouveau lien reçu par e-mail.</p>}
      </main>
    </div>
  );
}
