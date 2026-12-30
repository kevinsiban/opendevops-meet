// Tableau blanc d'une réunion ou d'une session de classe.
//
// - Un animateur (organisateur, formateur) l'ouvre : son navigateur dessine le tableau sur une toile 1600 × 900
//   et la publie comme un partage d'écran nommé « tableau-blanc ». Tout le monde le voit, l'enregistrement aussi,
//   et une personne qui arrive en cours de route reçoit l'image.
// - Les traits passent en direct par le canal de données (« meet-tableau ») : chacun les voit aussitôt, par-dessus
//   l'image. Dessinent : celui qui a ouvert le tableau, les animateurs, et un apprenant à qui l'on a donné la parole.
// - Plusieurs pages ; crayon, couleurs, épaisseurs, gomme, texte ; effacer la page ; télécharger la page (PNG),
//   et, dans une classe, enregistrer toutes les pages dans les supports de cours.
// - Le contenu est gardé dans le navigateur de l'animateur (rechargement de la page, réouverture du tableau).
import { FocusLayout, useDataChannel, useLocalParticipant, useRoomContext } from '@livekit/components-react';
import { LocalVideoTrack, RoomEvent, Track } from 'livekit-client';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api.js';
import { useConfirm } from './Dialog.jsx';

export const NOM_PISTE = 'tableau-blanc';
const TOPIC = 'meet-tableau';
const LARGEUR = 1600;
const HAUTEUR = 900;
const COULEURS = ['#1F1F1F', '#C25700', '#C62828', '#3B7D23', '#2F80ED', '#7E57C2'];
const EPAISSEURS = [['Fin', 0.0025], ['Moyen', 0.005], ['Épais', 0.01]];
const enc = new TextEncoder();
const dec = new TextDecoder();
const nouvelId = () => Math.random().toString(36).slice(2, 10);

// Celui qui publie la piste du tableau
export const publieTableau = (p) => Boolean(p) && [...p.trackPublications.values()].some((t) => t.trackName === NOM_PISTE);

// Qui peut dessiner : l'animateur qui a ouvert le tableau, les autres animateurs, un apprenant qui a la parole
export function peutDessiner(p) {
  if (!p) return false;
  const a = p.attributes || {};
  return publieTableau(p) || a.anime === '1' || Boolean(a.parole);
}

const TableauContext = createContext(null);
export const useTableau = () => useContext(TableauContext);

// Dessin d'une page sur un contexte 2D de taille w × h (coordonnées des éléments entre 0 et 1)
function dessinerPage(ctx, items, w, h, fond = true) {
  if (fond) { ctx.fillStyle = '#FFFFFF'; ctx.fillRect(0, 0, w, h); }
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  for (const it of items.values()) {
    if (it.type === 'txt') {
      ctx.fillStyle = it.color;
      ctx.font = `600 ${Math.max(10, it.size * h)}px Inter, "Segoe UI", Arial, sans-serif`;
      ctx.textBaseline = 'top';
      String(it.text).split('\n').forEach((l, i) => ctx.fillText(l, it.x * w, it.y * h + i * it.size * h * 1.25));
      continue;
    }
    if (!it.pts?.length) continue;
    ctx.strokeStyle = it.color;
    ctx.lineWidth = Math.max(1.5, it.w * w);
    ctx.beginPath();
    it.pts.forEach(([x, y], i) => (i ? ctx.lineTo(x * w, y * h) : ctx.moveTo(x * w, y * h)));
    if (it.pts.length === 1) ctx.lineTo(it.pts[0][0] * w + 0.1, it.pts[0][1] * h);
    ctx.stroke();
  }
}

function charger(cle) {
  try {
    const d = JSON.parse(localStorage.getItem(cle) || 'null');
    if (d?.pages?.length) return { pages: d.pages.map((p) => new Map(p.map((it) => [it.id, it]))), page: Math.min(d.page || 0, d.pages.length - 1) };
  } catch { /* stockage indisponible */ }
  return null;
}

function garder(cle, store) {
  try { localStorage.setItem(cle, JSON.stringify({ pages: store.pages.map((p) => [...p.values()]), page: store.page })); } catch { /* plein ou refusé */ }
}

// Fournit l'état du tableau à toute la réunion (à placer dans LiveKitRoom)
export function TableauProvider({ roomId, manage, classe, children }) {
  const room = useRoomContext();
  const { localParticipant } = useLocalParticipant();
  const cle = `meet-tableau-${roomId}`;
  const store = useRef(charger(cle) || { pages: [new Map()], page: 0 });
  const [version, setVersion] = useState(0);
  const [hote, setHote] = useState(null);          // identité de celui qui a ouvert le tableau (vu par tous)
  const [ouvert, setOuvert] = useState(false);     // je publie le tableau
  const toile = useRef(null);
  const piste = useRef(null);
  const rafraichir = useCallback(() => setVersion((v) => v + 1), []);

  // un animateur se signale (droit de dessiner au tableau)
  useEffect(() => {
    if (manage) localParticipant.setAttributes({ anime: '1' }).catch(() => {});
  }, [manage, localParticipant]);

  // qui publie le tableau : la piste « tableau-blanc » d'un participant
  useEffect(() => {
    const chercher = () => {
      const tous = [room.localParticipant, ...room.remoteParticipants.values()];
      const p = tous.find((x) => [...x.trackPublications.values()].some((t) => t.trackName === NOM_PISTE));
      setHote(p ? p.identity : null);
    };
    chercher();
    const ev = [RoomEvent.TrackPublished, RoomEvent.TrackUnpublished, RoomEvent.LocalTrackPublished, RoomEvent.LocalTrackUnpublished,
      RoomEvent.ParticipantDisconnected, RoomEvent.ParticipantConnected];
    ev.forEach((e) => room.on(e, chercher));
    return () => ev.forEach((e) => room.off(e, chercher));
  }, [room]);

  const { send } = useDataChannel(TOPIC, (msg) => {
    let d;
    try { d = JSON.parse(dec.decode(msg.payload)); } catch { return; }
    const de = msg.from;
    const s = store.current;
    if (d.t === 'full' || d.t === 'page') {
      if (!publieTableau(de)) return;  // seul celui qui a ouvert le tableau donne l'état complet et la page
      if (d.t === 'full') s.pages = d.pages.map((p) => new Map(p.map((it) => [it.id, it])));
      while (s.pages.length < (d.n || 1)) s.pages.push(new Map());
      s.page = Math.min(d.page || 0, s.pages.length - 1);
      rafraichir();
      return;
    }
    if (!peutDessiner(de)) return;
    const page = s.pages[d.page];
    if (!page) return;
    if (d.t === 'seg') {
      const it = page.get(d.id) || { id: d.id, type: 'trait', color: d.color, w: d.w, pts: [] };
      it.pts.push(...(d.pts || []).slice(0, 2000));
      page.set(d.id, it);
    } else if (d.t === 'txt') {
      page.set(d.id, { id: d.id, type: 'txt', color: d.color, size: d.size, x: d.x, y: d.y, text: String(d.text).slice(0, 500) });
    } else if (d.t === 'del') {
      (d.ids || []).forEach((id) => page.delete(id));
    } else if (d.t === 'clear') {
      if (de.attributes?.anime !== '1' && !publieTableau(de)) return;
      page.clear();
    }
    rafraichir();
  });
  const publier = useCallback((obj, a) => send(enc.encode(JSON.stringify(obj)), { reliable: true, ...(a ? { destinationIdentities: a } : {}) }), [send]);
  const etat = useCallback(() => ({ t: 'full', pages: store.current.pages.map((p) => [...p.values()]), page: store.current.page, n: store.current.pages.length }), []);

  // celui qui a ouvert le tableau : dessin de la toile publiée, sauvegarde, état complet aux arrivants
  useEffect(() => {
    if (!ouvert || !toile.current) return;
    const ctx = toile.current.getContext('2d');
    dessinerPage(ctx, store.current.pages[store.current.page], LARGEUR, HAUTEUR);
    garder(cle, store.current);
  }, [version, ouvert, cle]);
  useEffect(() => {
    if (!ouvert) return undefined;
    const arrive = (p) => publier(etat(), [p.identity]);
    room.on(RoomEvent.ParticipantConnected, arrive);
    // image redessinée chaque seconde : un abonné qui arrive reçoit tout de suite une image complète
    const t = setInterval(() => toile.current && dessinerPage(toile.current.getContext('2d'), store.current.pages[store.current.page], LARGEUR, HAUTEUR), 1000);
    return () => { room.off(RoomEvent.ParticipantConnected, arrive); clearInterval(t); };
  }, [ouvert, room, publier, etat]);

  // le tableau s'arrête si la piste est retirée (bouton du partage d'écran, permissions)
  useEffect(() => {
    const retire = (pub) => { if (pub.trackName === NOM_PISTE) { setOuvert(false); piste.current = null; } };
    room.on(RoomEvent.LocalTrackUnpublished, retire);
    return () => room.off(RoomEvent.LocalTrackUnpublished, retire);
  }, [room]);

  const ouvrir = useCallback(async () => {
    if (localParticipant.isScreenShareEnabled) await localParticipant.setScreenShareEnabled(false);
    const c = document.createElement('canvas');
    c.width = LARGEUR; c.height = HAUTEUR;
    dessinerPage(c.getContext('2d'), store.current.pages[store.current.page], LARGEUR, HAUTEUR);
    toile.current = c;
    const flux = c.captureStream(15);
    const track = new LocalVideoTrack(flux.getVideoTracks()[0]);  // piste fournie par l'application (toile)
    await localParticipant.publishTrack(track, { source: Track.Source.ScreenShare, name: NOM_PISTE, simulcast: false,
      videoEncoding: { maxBitrate: 1_500_000, maxFramerate: 15 } });
    piste.current = track;
    setOuvert(true);
    setTimeout(() => publier(etat()), 300);
  }, [localParticipant, publier, etat]);

  const fermer = useCallback(async () => {
    if (piste.current) await localParticipant.unpublishTrack(piste.current, true).catch(() => {});
    piste.current = null;
    setOuvert(false);
  }, [localParticipant]);

  // actions locales (envoyées à tous)
  const actions = useMemo(() => ({
    ajouterPoints(id, color, w, pts) {
      const page = store.current.pages[store.current.page];
      const it = page.get(id) || { id, type: 'trait', color, w, pts: [] };
      it.pts.push(...pts);
      page.set(id, it);
      rafraichir();
    },
    envoyerPoints(id, color, w, pts) { publier({ t: 'seg', page: store.current.page, id, color, w, pts }); },
    texte(x, y, text, color, size) {
      const id = nouvelId();
      store.current.pages[store.current.page].set(id, { id, type: 'txt', x, y, text, color, size });
      publier({ t: 'txt', page: store.current.page, id, x, y, text, color, size });
      rafraichir();
    },
    gommer(ids) {
      if (!ids.length) return;
      ids.forEach((id) => store.current.pages[store.current.page].delete(id));
      publier({ t: 'del', page: store.current.page, ids });
      rafraichir();
    },
    effacer() {
      store.current.pages[store.current.page].clear();
      publier({ t: 'clear', page: store.current.page });
      rafraichir();
    },
    allerA(n) {
      const s = store.current;
      while (s.pages.length <= n) s.pages.push(new Map());
      s.page = Math.max(0, n);
      publier({ t: 'page', page: s.page, n: s.pages.length });
      rafraichir();
    },
    image(n) {
      const c = document.createElement('canvas');
      c.width = LARGEUR; c.height = HAUTEUR;
      dessinerPage(c.getContext('2d'), store.current.pages[n], LARGEUR, HAUTEUR);
      return new Promise((ok) => c.toBlob(ok, 'image/png'));
    },
  }), [publier, rafraichir]);

  const valeur = { store, version, hote, ouvert, ouvrir, fermer, actions, roomId, manage, classe };
  return <TableauContext.Provider value={valeur}>{children}</TableauContext.Provider>;
}

// Bouton « Tableau blanc » de la barre (animateurs)
export function useBoutonTableau() {
  const tb = useTableau();
  const confirm = useConfirm();
  const { localParticipant } = useLocalParticipant();
  if (!tb?.manage) return null;
  const autre = tb.hote && tb.hote !== localParticipant.identity;
  const toggle = async () => {
    if (tb.ouvert) {
      if (await confirm({ titre: 'Fermer le tableau blanc ?', message: 'Il disparaît de l’écran des participants. Son contenu est gardé dans votre navigateur : vous le retrouvez en le rouvrant. Pensez à le télécharger ou à l’enregistrer dans les supports.', confirmer: 'Fermer le tableau' })) tb.fermer();
      return;
    }
    const message = localParticipant.isScreenShareEnabled
      ? 'Votre partage d’écran s’arrête et le tableau blanc le remplace, pour tous les participants et dans l’enregistrement.'
      : 'Une page blanche s’affiche pour tous les participants et dans l’enregistrement. Vous, les autres animateurs et les apprenants qui ont la parole pouvez y dessiner.';
    if (await confirm({ titre: 'Ouvrir le tableau blanc ?', message, confirmer: 'Ouvrir le tableau' })) {
      try { await tb.ouvrir(); } catch { /* partage refusé */ }
    }
  };
  return { ouvert: tb.ouvert, autre, toggle };
}

// Tableau affiché en grand : l'image publiée, et par-dessus, les traits en direct et les outils
export function TableauEnGrand({ trackRef, contentRect }) {
  const tb = useTableau();
  const room = useRoomContext();
  const confirm = useConfirm();
  const box = useRef(null);
  const canvas = useRef(null);
  const enCours = useRef(null);
  const enAttente = useRef([]);
  const [outil, setOutil] = useState('crayon');
  const [couleur, setCouleur] = useState(COULEURS[0]);
  const [epaisseur, setEpaisseur] = useState(EPAISSEURS[1][1]);
  const [saisie, setSaisie] = useState(null);  // { x, y, px, py, texte }
  const [msg, setMsg] = useState('');
  const [, forcer] = useState(0);
  const hote = tb?.hote;
  const moi = room.localParticipant;
  const dessine = peutDessiner(moi) || moi.identity === hote;
  const animateur = moi.identity === hote || moi.attributes?.anime === '1';
  const s = tb?.store.current;

  const zone = useCallback(() => {
    const el = box.current;
    const v = el?.querySelector('video');
    if (!el || !v) return null;
    return contentRect(v, el);
  }, [contentRect]);

  const redessiner = useCallback(() => {
    const c = canvas.current;
    const el = box.current;
    if (!c || !el || !s) return;
    const { width, height } = el.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    if (c.width !== Math.round(width * dpr)) { c.width = Math.round(width * dpr); c.height = Math.round(height * dpr); }
    const ctx = c.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const r = zone();
    if (!r) return;
    ctx.save();
    ctx.translate(r.x, r.y);
    dessinerPage(ctx, s.pages[s.page] || new Map(), r.w, r.h, false);
    ctx.restore();
  }, [s, zone]);

  useEffect(() => { redessiner(); }, [tb?.version, redessiner]);
  useEffect(() => {
    const el = box.current;
    if (!el) return undefined;
    const ro = new ResizeObserver(redessiner);
    ro.observe(el);
    const t = setInterval(redessiner, 1000);
    // les droits (parole) changent : on réaffiche les outils
    const maj = () => forcer((n) => n + 1);
    room.on(RoomEvent.ParticipantAttributesChanged, maj);
    return () => { ro.disconnect(); clearInterval(t); room.off(RoomEvent.ParticipantAttributesChanged, maj); };
  }, [redessiner, room]);

  // envoi groupé des points toutes les 40 ms
  useEffect(() => {
    if (!dessine) return undefined;
    const t = setInterval(() => {
      const it = enCours.current;
      if (it && enAttente.current.length) { tb.actions.envoyerPoints(it.id, it.color, it.w, enAttente.current); enAttente.current = []; }
    }, 40);
    return () => clearInterval(t);
  }, [dessine, tb]);

  if (!tb || !s) return <FocusLayout trackRef={trackRef} />;

  const point = (e) => {
    const r = zone();
    if (!r) return null;
    const b = box.current.getBoundingClientRect();
    const x = (e.clientX - b.left - r.x) / r.w;
    const y = (e.clientY - b.top - r.y) / r.h;
    return x < 0 || x > 1 || y < 0 || y > 1 ? null : [Math.round(x * 10000) / 10000, Math.round(y * 10000) / 10000];
  };
  const sousLePoint = (p) => {
    const ids = [];
    const rayon = 0.012;
    for (const it of s.pages[s.page].values()) {
      if (it.type === 'txt') {
        if (p[0] >= it.x - rayon && p[0] <= it.x + 0.02 * String(it.text).length * it.size / 0.03 && p[1] >= it.y - rayon && p[1] <= it.y + it.size * 1.4) ids.push(it.id);
      } else if (it.pts.some(([x, y]) => Math.hypot((x - p[0]) * 16 / 9, y - p[1]) < rayon + it.w)) ids.push(it.id);
    }
    return ids;
  };
  const down = (e) => {
    const p = point(e);
    if (!p) return;
    if (outil === 'texte') {
      const b = box.current.getBoundingClientRect();
      setSaisie({ x: p[0], y: p[1], px: e.clientX - b.left, py: e.clientY - b.top, texte: '' });
      return;
    }
    e.currentTarget.setPointerCapture(e.pointerId);
    if (outil === 'gomme') { enCours.current = { gomme: true }; tb.actions.gommer(sousLePoint(p)); return; }
    const it = { id: nouvelId(), color: couleur, w: epaisseur };
    enCours.current = it;
    enAttente.current = [p];
    tb.actions.ajouterPoints(it.id, it.color, it.w, [p]);
  };
  const move = (e) => {
    const it = enCours.current;
    if (!it) return;
    const p = point(e);
    if (!p) return;
    if (it.gomme) { tb.actions.gommer(sousLePoint(p)); return; }
    enAttente.current.push(p);
    tb.actions.ajouterPoints(it.id, it.color, it.w, [p]);
  };
  const up = () => {
    const it = enCours.current;
    if (it && !it.gomme && enAttente.current.length) tb.actions.envoyerPoints(it.id, it.color, it.w, enAttente.current);
    enAttente.current = [];
    enCours.current = null;
  };
  const valider = () => {
    if (saisie?.texte.trim()) tb.actions.texte(saisie.x, saisie.y, saisie.texte.trim(), couleur, epaisseur >= 0.01 ? 0.05 : epaisseur >= 0.005 ? 0.035 : 0.025);
    setSaisie(null);
  };
  const effacer = async () => {
    if (await confirm({ titre: 'Effacer cette page ?', message: 'Tout ce qui est dessiné sur la page disparaît, chez tous les participants.', confirmer: 'Effacer la page', danger: true })) tb.actions.effacer();
  };
  const telecharger = async () => {
    const blob = await tb.actions.image(s.page);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = `tableau-page-${s.page + 1}.png`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  };
  const classe = tb.classe;
  const versSupports = async () => {
    const n = s.pages.filter((p) => p.size).length;
    if (!n) { setMsg('Le tableau est vide.'); return; }
    if (!(await confirm({ titre: `Enregistrer ${n} page${n > 1 ? 's' : ''} dans les supports ?`, message: 'Chaque page devient une image PNG dans les supports de la classe, rattachée à cette session : les apprenants pourront la télécharger.', confirmer: 'Enregistrer' }))) return;
    setMsg('Enregistrement…');
    try {
      let k = 0;
      for (let i = 0; i < s.pages.length; i += 1) {
        if (!s.pages[i].size) continue;
        const form = new FormData();
        form.append('fichier', await tb.actions.image(i), `Tableau blanc - page ${i + 1}.png`);
        form.append('seance_id', tb.roomId);
        await api.upload(`/api/classes/${classe.id}/supports`, form);
        k += 1;
      }
      setMsg(`${k} page${k > 1 ? 's' : ''} enregistrée${k > 1 ? 's' : ''} dans les supports de la classe.`);
    } catch (e) { setMsg(e.message); }
  };
  const hoteMoi = moi.identity === hote;

  return (
    <div ref={box} className="annot-box tableau-box">
      <FocusLayout trackRef={trackRef} />
      <canvas ref={canvas} className={`annot-canvas ${dessine ? 'on' : ''} ${outil === 'gomme' ? 'gomme' : outil === 'texte' ? 'texte' : ''}`}
        onPointerDown={dessine ? down : undefined} onPointerMove={dessine ? move : undefined}
        onPointerUp={dessine ? up : undefined} onPointerCancel={dessine ? up : undefined} />
      {saisie && (
        <textarea className="tableau-saisie" autoFocus style={{ left: saisie.px, top: saisie.py, color: couleur }} value={saisie.texte} rows={2}
          aria-label="Texte à écrire sur le tableau" placeholder="Votre texte, puis Entrée"
          onChange={(e) => setSaisie({ ...saisie, texte: e.target.value })} onBlur={valider}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); valider(); } if (e.key === 'Escape') setSaisie(null); }} />
      )}
      <div className="annot-tools tableau-outils" role="toolbar" aria-label="Outils du tableau blanc">
        {dessine && <>
          {[['crayon', 'Crayon'], ['gomme', 'Gomme'], ['texte', 'Texte']].map(([k, l]) => (
            <button key={k} className={`btn small ghost ${outil === k ? 'sel' : ''}`} aria-pressed={outil === k} onClick={() => setOutil(k)}>{l}</button>
          ))}
          <span className="annot-sep" />
          {COULEURS.map((c) => <button key={c} className={`annot-color ${c === couleur ? 'sel' : ''}`} style={{ background: c }} aria-label={`Couleur ${c}`} onClick={() => setCouleur(c)} />)}
          <select className="tableau-epaisseur" aria-label="Épaisseur" value={epaisseur} onChange={(e) => setEpaisseur(Number(e.target.value))}>
            {EPAISSEURS.map(([l, v]) => <option key={l} value={v}>{l}</option>)}
          </select>
          <span className="annot-sep" />
        </>}
        <span className="tableau-pages" aria-live="polite">
          {hoteMoi && <button className="btn small ghost" disabled={s.page === 0} aria-label="Page précédente" onClick={() => tb.actions.allerA(s.page - 1)}>‹</button>}
          <span className="small">Page {s.page + 1} / {s.pages.length}</span>
          {hoteMoi && <button className="btn small ghost" aria-label={s.page === s.pages.length - 1 ? 'Nouvelle page' : 'Page suivante'} onClick={() => tb.actions.allerA(s.page + 1)}>{s.page === s.pages.length - 1 ? '+' : '›'}</button>}
        </span>
        {animateur && <><span className="annot-sep" /><button className="btn small ghost" onClick={effacer}>Effacer la page</button></>}
        {hoteMoi && <button className="btn small ghost" onClick={telecharger}>Télécharger</button>}
        {hoteMoi && classe && <button className="btn small ghost" onClick={versSupports}>Vers les supports</button>}
      </div>
      {!dessine && <div className="tableau-info small">Tableau blanc : levez la main pour demander la parole et dessiner.</div>}
      {msg && <div className="tableau-info small" role="status">{msg} <button className="lien-clair" onClick={() => setMsg('')}>OK</button></div>}
    </div>
  );
}
