// Écran de réunion recomposé à partir des briques officielles de LiveKit, avec :
//  - la main levée (attribut « main » du participant, icône sur sa vignette) ;
//  - le dessin sur le partage d'écran par la personne qui partage (traits envoyés en direct) ;
//  - une discussion avec émoticônes et partage de fichiers.
import {
  CarouselLayout, ConnectionStateToast, FocusLayout, FocusLayoutContainer, GridLayout,
  LayoutContextProvider, ParticipantTile, RoomAudioRenderer, isTrackReference, useChat, useCreateLayoutContext,
  useDataChannel, useLocalParticipant, useParticipantAttributes, usePinnedTracks, useRoomContext,
  useIsMuted, useSpeakingParticipants, useTrackRefContext, useTracks,
} from '@livekit/components-react';
import { ParticipantEvent, RoomEvent, Track } from 'livekit-client';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useConfirm } from './Dialog.jsx';
import { taille } from './Recording.jsx';
import { colorFor, initials } from '../api.js';
import { NOM_PISTE, TableauEnGrand } from './Tableau.jsx';

export const MeetingContext = createContext({ token: '', drawMode: false, setDrawMode: () => {}, stats: { current: {} } });
const useMeeting = () => useContext(MeetingContext);

const enc = new TextEncoder();
const dec = new TextDecoder();
const sameTrack = (a, b) => a && b && a.participant.identity === b.participant.identity && a.source === b.source;

// --- Main levée ------------------------------------------------------------------

export function HandIcon({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M18 11V6a2 2 0 0 0-4 0v5M14 10V4a2 2 0 0 0-4 0v6M10 10.5V6a2 2 0 0 0-4 0v8" />
      <path d="M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15" />
    </svg>
  );
}

export function useHandRaised(participant) {
  const { attributes } = useParticipantAttributes({ participant });
  return Boolean(attributes?.main);
}

export function useMainLevee() {
  const { localParticipant } = useLocalParticipant();
  const raised = useHandRaised(localParticipant);
  const confirm = useConfirm();
  const toggle = async () => {
    const ok = await confirm(raised
      ? { titre: 'Baisser la main ?', message: 'L’icône de main levée disparaît de votre vignette.', confirmer: 'Baisser la main' }
      : { titre: 'Lever la main ?', message: 'Une icône de main apparaît sur votre vignette : l’organisateur saura que vous souhaitez prendre la parole.', confirmer: 'Lever la main' });
    if (ok) localParticipant.setAttributes({ main: raised ? '' : String(Date.now()) }).catch(() => {});
  };
  return { raised, toggle };
}

function Tile() {
  const trackRef = useTrackRefContext();
  const raised = useHandRaised(trackRef.participant);
  const muet = useIsMuted(trackRef);
  const video = isTrackReference(trackRef) && !muet;
  const nom = trackRef.participant.name || trackRef.participant.identity || '';
  return (
    <div className="meet-tile">
      <ParticipantTile trackRef={trackRef} />
      {!video && trackRef.source !== Track.Source.ScreenShare && (
        <span className="tuile-initiales" aria-hidden="true" style={{ background: colorFor(nom) }}>{initials(nom)}</span>
      )}
      {raised && trackRef.source !== Track.Source.ScreenShare && (
        <span className="hand-badge" title="Main levée"><HandIcon size={14} />Main levée</span>
      )}
    </div>
  );
}

// --- Dessin sur le partage d'écran ------------------------------------------------------

const COULEURS = ['#FF6600', '#E5484D', '#669933', '#2F80ED', '#FFFFFF'];

export function contentRect(video, box) {
  // zone réellement occupée par l'image (affichage « contain »), relative au conteneur
  const b = box.getBoundingClientRect();
  const v = video.getBoundingClientRect();
  const vw = video.videoWidth || v.width;
  const vh = video.videoHeight || v.height;
  const scale = Math.min(v.width / vw, v.height / vh);
  const w = vw * scale;
  const h = vh * scale;
  return { x: v.left - b.left + (v.width - w) / 2, y: v.top - b.top + (v.height - h) / 2, w, h };
}

function Annotations({ trackRef }) {
  const room = useRoomContext();
  const { drawMode, setDrawMode } = useMeeting();
  const box = useRef(null);
  const canvas = useRef(null);
  const strokes = useRef(new Map());
  const current = useRef(null);
  const pending = useRef([]);
  const [color, setColor] = useState(COULEURS[0]);
  const confirm = useConfirm();
  const isSharer = trackRef.participant.isLocal;
  const sid = trackRef.publication?.trackSid;
  const canDraw = isSharer && drawMode;

  const redraw = useCallback(() => {
    const c = canvas.current;
    const el = box.current;
    const video = el?.querySelector('video');
    if (!c || !el) return;
    const { width, height } = el.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    if (c.width !== Math.round(width * dpr)) { c.width = Math.round(width * dpr); c.height = Math.round(height * dpr); }
    const ctx = c.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    if (!video) return;
    const r = contentRect(video, el);
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    for (const s of strokes.current.values()) {
      if (s.pts.length < 1) continue;
      ctx.strokeStyle = s.color;
      ctx.lineWidth = Math.max(2, s.w * r.w);
      ctx.beginPath();
      s.pts.forEach(([x, y], i) => (i ? ctx.lineTo(r.x + x * r.w, r.y + y * r.h) : ctx.moveTo(r.x + x * r.w, r.y + y * r.h)));
      if (s.pts.length === 1) ctx.lineTo(r.x + s.pts[0][0] * r.w + 0.1, r.y + s.pts[0][1] * r.h);
      ctx.stroke();
    }
  }, []);

  const { send } = useDataChannel('meet-annot', (msg) => {
    try {
      const d = JSON.parse(dec.decode(msg.payload));
      if (d.sid !== sid) return;
      if (d.t === 'clear') strokes.current.clear();
      if (d.t === 'full') strokes.current = new Map(d.strokes.map((s) => [s.id, s]));
      if (d.t === 'seg') {
        const s = strokes.current.get(d.id) || { id: d.id, color: d.color, w: d.w, pts: [] };
        s.pts.push(...d.pts);
        strokes.current.set(d.id, s);
      }
      redraw();
    } catch { /* message ignoré */ }
  });
  const publish = useCallback((obj, to) => send(enc.encode(JSON.stringify(obj)), { reliable: true, ...(to ? { destinationIdentities: to } : {}) }), [send]);

  // les traits disparaissent quand le partage change
  useEffect(() => { strokes.current.clear(); redraw(); }, [sid, redraw]);

  // nouveaux arrivants : la personne qui partage leur envoie les traits déjà tracés
  useEffect(() => {
    if (!isSharer) return undefined;
    const onJoin = (p) => publish({ t: 'full', sid, strokes: [...strokes.current.values()] }, [p.identity]);
    room.on(RoomEvent.ParticipantConnected, onJoin);
    return () => room.off(RoomEvent.ParticipantConnected, onJoin);
  }, [room, isSharer, sid, publish]);

  // suivre la taille de l'image
  useEffect(() => {
    const el = box.current;
    if (!el) return undefined;
    const ro = new ResizeObserver(redraw);
    ro.observe(el);
    const t = setInterval(redraw, 1000);
    return () => { ro.disconnect(); clearInterval(t); };
  }, [redraw]);

  // envoi groupé des points toutes les 40 ms
  useEffect(() => {
    if (!canDraw) return undefined;
    const t = setInterval(() => {
      const s = current.current;
      if (s && pending.current.length) {
        publish({ t: 'seg', sid, id: s.id, color: s.color, w: s.w, pts: pending.current });
        pending.current = [];
      }
    }, 40);
    return () => clearInterval(t);
  }, [canDraw, sid, publish]);

  const point = (e) => {
    const el = box.current;
    const video = el.querySelector('video');
    if (!video) return null;
    const r = contentRect(video, el);
    const b = el.getBoundingClientRect();
    const x = (e.clientX - b.left - r.x) / r.w;
    const y = (e.clientY - b.top - r.y) / r.h;
    return x < 0 || x > 1 || y < 0 || y > 1 ? null : [Math.round(x * 10000) / 10000, Math.round(y * 10000) / 10000];
  };
  const down = (e) => {
    const p = point(e);
    if (!p) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const s = { id: Math.random().toString(36).slice(2, 10), color, w: 0.004, pts: [p] };
    strokes.current.set(s.id, s);
    current.current = s;
    pending.current = [p];
    redraw();
  };
  const move = (e) => {
    const s = current.current;
    if (!s) return;
    const p = point(e);
    if (!p) return;
    s.pts.push(p);
    pending.current.push(p);
    redraw();
  };
  const up = () => {
    const s = current.current;
    if (s && pending.current.length) publish({ t: 'seg', sid, id: s.id, color: s.color, w: s.w, pts: pending.current });
    pending.current = [];
    current.current = null;
  };
  const clear = async () => {
    if (!(await confirm({ titre: 'Effacer tous les dessins ?', message: 'Les traits disparaissent aussi chez tous les participants.', confirmer: 'Tout effacer', danger: true }))) return;
    strokes.current.clear(); redraw(); publish({ t: 'clear', sid });
  };
  const stopDrawing = async () => {
    if (await confirm({ titre: 'Terminer le dessin ?', message: 'Les traits restent affichés jusqu’à ce que vous les effaciez ou que le partage s’arrête.', confirmer: 'Terminer le dessin' })) setDrawMode(false);
  };

  return (
    <div ref={box} className="annot-box">
      <FocusLayout trackRef={trackRef} />
      <canvas ref={canvas} className={`annot-canvas ${canDraw ? 'on' : ''}`}
        onPointerDown={canDraw ? down : undefined} onPointerMove={canDraw ? move : undefined}
        onPointerUp={canDraw ? up : undefined} onPointerCancel={canDraw ? up : undefined} />
      {canDraw && (
        <div className="annot-tools" role="toolbar" aria-label="Outils de dessin">
          {COULEURS.map((c) => (
            <button key={c} className={`annot-color ${c === color ? 'sel' : ''}`} style={{ background: c }}
              aria-label={`Couleur ${c}`} onClick={() => setColor(c)} />
          ))}
          <span className="annot-sep" />
          <button className="btn small ghost" onClick={clear}>Tout effacer</button>
          <button className="btn small ghost" onClick={stopDrawing}>Terminer le dessin</button>
        </div>
      )}
    </div>
  );
}

export function useDessin() {
  const { isScreenShareEnabled: partage, localParticipant } = useLocalParticipant();
  // le tableau blanc a ses propres outils : pas de « dessin sur le partage » pour lui
  const isScreenShareEnabled = partage && localParticipant.getTrackPublication(Track.Source.ScreenShare)?.trackName !== NOM_PISTE;
  const { drawMode, setDrawMode } = useMeeting();
  const confirm = useConfirm();
  useEffect(() => { if (!isScreenShareEnabled) setDrawMode(false); }, [isScreenShareEnabled, setDrawMode]);
  const toggle = async () => {
    const ok = await confirm(drawMode
      ? { titre: 'Terminer le dessin ?', message: 'Les traits restent affichés jusqu’à ce que vous les effaciez ou que le partage s’arrête.', confirmer: 'Terminer le dessin' }
      : { titre: 'Dessiner sur votre partage d’écran ?', message: 'Tracez directement sur l’image partagée : tous les participants voient vos traits en direct. Les dessins ne figurent pas dans l’enregistrement.', confirmer: 'Activer le dessin' });
    if (ok) setDrawMode(!drawMode);
  };
  return { visible: isScreenShareEnabled, drawMode, toggle };
}

// --- Discussion : émoticônes et fichiers -----------------------------------------------

const EMOTICONES = ['😀', '😂', '😊', '😍', '😉', '😎', '🤔', '😮', '😅', '😢', '😡', '🥳',
  '👍', '👎', '👏', '🙌', '🙏', '🤝', '👋', '💪', '❤️', '🔥', '🎉', '✅', '❌', '💡', '👀', '💯'];

function heure(ts) {
  return new Date(ts).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
}

export function Chat({ visible, onUnread }) {
  const { token, stats } = useMeeting();
  const { localParticipant } = useLocalParticipant();
  const { chatMessages, send, isSending } = useChat();
  const [files, setFiles] = useState([]);
  const [text, setText] = useState('');
  const [emojis, setEmojis] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const input = useRef(null);
  const fileInput = useRef(null);
  const list = useRef(null);
  const show = visible;

  const { send: sendFileMsg } = useDataChannel('meet-fichiers', (msg) => {
    try {
      const f = JSON.parse(dec.decode(msg.payload));
      setFiles((l) => [...l, { ...f, from: msg.from?.name || msg.from?.identity || f.auteur, local: false, ts: Date.now() }]);
    } catch { /* ignoré */ }
  });

  const items = useMemo(() => [
    ...chatMessages.map((m) => ({ kind: 'texte', id: m.id, ts: m.timestamp, from: m.from?.name || m.from?.identity || '', local: m.from?.isLocal, text: m.message })),
    ...files.map((f) => ({ kind: 'fichier', ...f })),
  ].sort((a, b) => a.ts - b.ts), [chatMessages, files]);

  // pastille « non lus » sur le bouton Discussion (envoyée seulement quand le nombre change)
  const seen = useRef(0);
  const lastUnread = useRef(-1);
  useEffect(() => {
    if (show) seen.current = items.length;
    const unread = show ? 0 : items.slice(seen.current).filter((i) => !i.local).length;
    if (unread !== lastUnread.current) {
      lastUnread.current = unread;
      onUnread?.(unread);
    }
  }, [items, show, onUnread]);
  useEffect(() => { if (stats?.current) stats.current.fichiers = files.length; }, [files.length, stats]);

  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight }); }, [items.length, show]);

  const submit = async (e) => {
    e.preventDefault();
    const t = text.trim();
    if (!t) return;
    await send(t);
    setText('');
    setEmojis(false);
  };

  const addEmoji = (em) => {
    const el = input.current;
    const start = el?.selectionStart ?? text.length;
    const end = el?.selectionEnd ?? text.length;
    const next = text.slice(0, start) + em + text.slice(end);
    setText(next);
    requestAnimationFrame(() => { el?.focus(); el?.setSelectionRange(start + em.length, start + em.length); });
  };

  const confirm = useConfirm();
  const upload = async (file) => {
    if (!file) return;
    if (!(await confirm({ titre: `Partager « ${file.name} » ?`, message: `Le fichier (${taille(file.size) || '0 Mo'}) sera disponible pour tous les participants de la réunion, puis supprimé 24 heures après la fin.`, confirmer: 'Partager le fichier' }))) {
      if (fileInput.current) fileInput.current.value = '';
      return;
    }
    setErr(''); setBusy(true);
    try {
      const fd = new FormData();
      fd.append('fichier', file);
      const res = await fetch('/api/meeting-files', { method: 'POST', headers: { Authorization: `Bearer ${token}` }, body: fd });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Envoi du fichier impossible.');
      await sendFileMsg(enc.encode(JSON.stringify(data)), { reliable: true });
      setFiles((l) => [...l, { ...data, from: localParticipant.name || 'Vous', local: true, ts: Date.now() }]);
    } catch (ex) { setErr(ex.message); } finally {
      setBusy(false);
      if (fileInput.current) fileInput.current.value = '';
    }
  };

  const download = async (f) => {
    setErr('');
    const res = await fetch(`/api/meeting-files/${encodeURIComponent(f.id)}`, { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) { setErr((await res.json().catch(() => ({}))).detail || 'Téléchargement impossible.'); return; }
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement('a');
    a.href = url; a.download = f.nom;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  };

  if (!show) return null;
  return (
    <div className="meet-chat" role="tabpanel" aria-label="Discussion">
      <div className="meet-chat-list" ref={list}>
        {items.length === 0 && <p className="muted small" style={{ margin: 0 }}>Aucun message pour l’instant. Les fichiers partagés restent disponibles 24 heures après la réunion.</p>}
        {items.map((i) => (
          <div key={`${i.kind}-${i.id}`} className={`meet-msg ${i.local ? 'me' : ''}`}>
            <span className="meet-msg-meta"><b>{i.local ? 'Vous' : i.from}</b> <time>{heure(i.ts)}</time></span>
            {i.kind === 'texte'
              ? <span className="meet-msg-body">{i.text}</span>
              : (
                <span className="meet-file">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#FFB27A" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" /><path d="M14 3v6h6" /></svg>
                  <span className="meet-file-nom">{i.nom} · {taille(i.taille)}</span>
                  <button type="button" className="lien-clair" onClick={() => download(i)}>Télécharger</button>
                </span>
              )}
          </div>
        ))}
      </div>
      {err && <p className="small" style={{ margin: '0 14px', color: '#FF8A80' }}>{err}</p>}
      {emojis && (
        <div className="meet-emojis" role="listbox" aria-label="Émoticônes">
          {EMOTICONES.map((em) => <button key={em} type="button" onClick={() => addEmoji(em)} aria-label={`Ajouter ${em}`}>{em}</button>)}
        </div>
      )}
      <form className="meet-chat-form" onSubmit={submit}>
        <button type="button" className="icon-btn" onClick={() => setEmojis((v) => !v)} aria-label="Émoticônes" aria-pressed={emojis} title="Émoticônes">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M8 14s1.5 2 4 2 4-2 4-2M9 9.5h.01M15 9.5h.01" /></svg>
        </button>
        <button type="button" className="icon-btn" onClick={() => fileInput.current?.click()} disabled={busy} aria-label="Joindre un fichier" title="Joindre un fichier (25 Mo maximum)">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m21.4 11.1-9.2 9.2a6 6 0 0 1-8.5-8.5l9.2-9.2a4 4 0 0 1 5.7 5.7l-9.2 9.2a2 2 0 0 1-2.8-2.8l8.5-8.5" /></svg>
        </button>
        <input ref={fileInput} type="file" hidden onChange={(e) => upload(e.target.files?.[0])} />
        <input ref={input} className="meet-chat-input" placeholder={busy ? 'Envoi du fichier…' : 'Votre message'} value={text}
          onChange={(e) => setText(e.target.value)} maxLength={2000} aria-label="Message" />
        <button className="btn primary" disabled={isSending || !text.trim()}>Envoyer</button>
      </form>
    </div>
  );
}

// Si l'organisateur retire le partage d'écran, le partage en cours s'arrête aussitôt
function ScreenShareGuard() {
  const { localParticipant } = useLocalParticipant();
  useEffect(() => {
    const check = () => {
      const sources = localParticipant.permissions?.canPublishSources || [];
      const allowed = localParticipant.permissions?.canPublish !== false && (sources.length === 0 || sources.includes(3));
      if (!allowed && localParticipant.isScreenShareEnabled) localParticipant.setScreenShareEnabled(false).catch(() => {});
    };
    localParticipant.on(ParticipantEvent.ParticipantPermissionsChanged, check);
    return () => { localParticipant.off(ParticipantEvent.ParticipantPermissionsChanged, check); };
  }, [localParticipant]);
  return null;
}

// --- Mise en page ------------------------------------------------------------------

function useMobile() {
  const q = '(max-width: 600px)';
  const [m, setM] = useState(() => typeof window !== 'undefined' && window.matchMedia(q).matches);
  useEffect(() => {
    const mq = window.matchMedia(q);
    const f = () => setM(mq.matches);
    mq.addEventListener('change', f);
    return () => mq.removeEventListener('change', f);
  }, []);
  return m;
}

export function Conference() {
  const layout = useCreateLayoutContext();
  const mobile = useMobile();
  const tracks = useTracks(
    [{ source: Track.Source.Camera, withPlaceholder: true }, { source: Track.Source.ScreenShare, withPlaceholder: false }],
    { updateOnlyOn: [RoomEvent.ActiveSpeakersChanged], onlySubscribed: false },
  );
  const screens = tracks.filter(isTrackReference).filter((t) => t.publication.source === Track.Source.ScreenShare);
  const pinned = usePinnedTracks(layout)?.[0];
  const speakers = useSpeakingParticipants();
  // sur un téléphone : la personne qui parle en grand (sinon le premier autre participant), les autres en bande
  const parleur = useRef(null);
  const auto = useRef(null);
  let focus = pinned;
  if (!focus && mobile && tracks.length > 1) {
    const actif = speakers.find((p) => !p.isLocal);
    if (actif) parleur.current = actif.identity;
    focus = tracks.find((t) => t.source === Track.Source.Camera && t.participant.identity === parleur.current)
      || tracks.find((t) => t.source === Track.Source.Camera && !t.participant.isLocal) || tracks[0];
  }
  const others = tracks.filter((t) => !sameTrack(t, focus));

  // un partage d'écran (y compris le sien, pour pouvoir dessiner dessus) passe au premier plan
  useEffect(() => {
    const ready = screens.find((t) => t.publication.isSubscribed || t.participant.isLocal);
    if (ready && !auto.current) {
      layout.pin.dispatch?.({ msg: 'set_pin', trackReference: ready });
      auto.current = ready;
    } else if (auto.current && !screens.some((t) => t.publication.trackSid === auto.current.publication.trackSid)) {
      layout.pin.dispatch?.({ msg: 'clear_pin' });
      auto.current = null;
    }
  }, [screens.map((t) => `${t.publication.trackSid}_${t.publication.isSubscribed}`).join(), layout.pin]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="lk-video-conference">
      <LayoutContextProvider value={layout}>
        <div className="lk-video-conference-inner">
          {focus ? (
            <div className={`lk-focus-layout-wrapper ${mobile ? 'mobile' : ''}`}>
              <FocusLayoutContainer>
                <CarouselLayout tracks={others} orientation={mobile ? 'horizontal' : undefined}><Tile /></CarouselLayout>
                {focus.source === Track.Source.ScreenShare && isTrackReference(focus)
                  ? (focus.publication.trackName === NOM_PISTE
                    ? <TableauEnGrand trackRef={focus} contentRect={contentRect} />
                    : <Annotations trackRef={focus} />)
                  : <FocusLayout trackRef={focus} />}
              </FocusLayoutContainer>
            </div>
          ) : (
            <div className="lk-grid-layout-wrapper">
              <GridLayout tracks={tracks}><Tile /></GridLayout>
            </div>
          )}
        </div>
      </LayoutContextProvider>
      <RoomAudioRenderer />
      <ConnectionStateToast />
      <ScreenShareGuard />
    </div>
  );
}
