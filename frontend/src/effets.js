// Effets de caméra : flou et remplacement de l'arrière-plan, calculés dans le navigateur.
//
// - La bibliothèque @livekit/track-processors (chargée à la demande) découpe la personne avec le
//   modèle MediaPipe « selfie segmenter ». Ses fichiers sont servis par Meet (/mediapipe/…, copiés à la
//   compilation) ; à défaut, la bibliothèque les prend sur ses serveurs d'origine.
// - Le choix est gardé dans le navigateur : par salle de réunion (ou session de classe), et le dernier choix sert
//   de valeur par défaut ailleurs. « Mon image » reste dans le navigateur, elle n'est jamais envoyée.
// - Ordre de priorité à l'arrivée : choix fait pour cette salle de réunion > fond par défaut de la salle de réunion ou de la classe
//   > dernier choix ailleurs > flou par défaut pour les invités externes (si l'administrateur l'a activé).

import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from './api.js';

export const FLOUS = [
  { valeur: 'flou-leger', nom: 'Flou léger', rayon: 10 },
  { valeur: 'flou-fort', nom: 'Flou fort', rayon: 25 },
];
const CLE_DERNIER = 'meet.effet';
const CLE_PERSO = 'meet.effet.image';
const MAX_PERSO = 3 * 1024 * 1024; // une image encodée en base64 dans le stockage du navigateur

const lire = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const ecrire = (k, v) => { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); return true; } catch { return false; } };

let catalogue = null;
export function chargerCatalogue() {
  if (!catalogue) catalogue = api.get('/api/arriere-plans').catch(() => ({ reglages: { flou: false, catalogue: false, image_perso: false }, images: [] }));
  return catalogue;
}

let lib = null;
const chargerLib = () => { if (!lib) lib = import('@livekit/track-processors'); return lib; };

let support = null;
export async function effetsPossibles() {
  if (support === null) {
    try { support = (await chargerLib()).supportsBackgroundProcessors(); } catch { support = false; }
  }
  return support;
}

// Fichiers du modèle : ceux de Meet s'ils ont été copiés à la compilation, sinon ceux d'origine
// (une adresse absente renvoie la page de l'application : on vérifie le type de contenu)
const present = (chemin) => fetch(chemin, { method: 'HEAD' })
  .then((r) => r.ok && !(r.headers.get('content-type') || '').includes('text/html')).catch(() => false);
let assets = null;
function cheminsModele() {
  if (!assets) {
    assets = Promise.all([present('/mediapipe/wasm/vision_wasm_internal.wasm'), present('/mediapipe/selfie_segmenter.tflite')])
      .then(([wasm, modele]) => ({
        ...(wasm ? { tasksVisionFileSet: `${location.origin}/mediapipe/wasm` } : {}),
        ...(modele ? { modelAssetPath: `${location.origin}/mediapipe/selfie_segmenter.tflite` } : {}),
      }));
  }
  return assets;
}

export function imagePerso() { return lire(CLE_PERSO); }

export function enregistrerImagePerso(fichier) {
  return new Promise((resolve, reject) => {
    if (!/^image\/(jpeg|png|webp)$/.test(fichier.type)) { reject(new Error('Choisissez une image JPG, PNG ou WebP.')); return; }
    const r = new FileReader();
    r.onload = () => {
      if (String(r.result).length > MAX_PERSO || !ecrire(CLE_PERSO, String(r.result))) reject(new Error('Image trop lourde pour être gardée dans le navigateur (2 Mo environ au plus).'));
      else resolve(String(r.result));
    };
    r.onerror = () => reject(new Error('Lecture de l’image impossible.'));
    r.readAsDataURL(fichier);
  });
}

// Options proposées, selon les réglages de l'administrateur
export function options(cat) {
  const r = cat?.reglages || {};
  const out = [{ valeur: '', nom: 'Aucun effet' }];
  if (r.flou) out.push(...FLOUS);
  if (r.catalogue) out.push(...(cat.images || []).map((i) => ({ valeur: i.valeur, nom: i.nom, url: i.url })));
  if (r.image_perso && imagePerso()) out.push({ valeur: 'perso', nom: 'Mon image', url: imagePerso() });
  return out;
}

function permis(valeur, opts) { return opts.some((o) => o.valeur === valeur); }

// Choix de l'effet pour une salle de réunion : { valeur, choisir, opts, possible, defaut }
export function useEffet({ cle, defaut = '', externe = false, attendre = false }) {
  const [cat, setCat] = useState(null);
  const [possible, setPossible] = useState(null);
  const [valeur, setValeur] = useState(null);
  const [, rafraichir] = useState(0);
  useEffect(() => { chargerCatalogue().then(setCat); effetsPossibles().then(setPossible); }, []);
  const opts = useMemo(() => (cat ? options(cat) : [{ valeur: '', nom: 'Aucun effet' }]), [cat, valeur]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!cat || valeur !== null || attendre) return;
    const candidats = [lire(`${CLE_DERNIER}.${cle}`), defaut, lire(CLE_DERNIER), externe && cat.reglages?.flou_externes_defaut ? 'flou-leger' : ''];
    setValeur(candidats.find((v) => v != null && v !== '' && permis(v, opts)) ?? '');
  }, [cat, cle, defaut, externe, opts, valeur, attendre]);
  const choisir = useCallback((v) => {
    setValeur(v);
    ecrire(`${CLE_DERNIER}.${cle}`, v);
    ecrire(CLE_DERNIER, v);
  }, [cle]);
  return {
    valeur: possible === false ? '' : (valeur ?? ''), choisir, opts, possible, defaut, reglages: cat?.reglages || {},
    pret: cat !== null && valeur !== null, rafraichir: () => rafraichir((x) => x + 1),
  };
}

// Applique (ou retire) l'effet sur une piste vidéo locale de LiveKit
export async function appliquer(piste, valeur, opts) {
  if (!piste) return;
  const actuel = piste.getProcessor?.();
  if (!valeur) {
    if (actuel) await piste.stopProcessor();
    return;
  }
  if (!(await effetsPossibles())) return;
  const { BackgroundProcessor } = await chargerLib();
  const flou = FLOUS.find((f) => f.valeur === valeur);
  const image = !flou && opts.find((o) => o.valeur === valeur)?.url;
  if (!flou && !image) { if (actuel) await piste.stopProcessor(); return; }
  const mode = flou ? { mode: 'background-blur', blurRadius: flou.rayon }
    : { mode: 'virtual-background', imagePath: image.startsWith('data:') ? image : new URL(image, location.origin).href };
  if (actuel && typeof actuel.switchTo === 'function') {
    await actuel.switchTo(mode);
    return;
  }
  const assetPaths = await cheminsModele();
  await piste.setProcessor(BackgroundProcessor({ ...mode, ...(Object.keys(assetPaths).length ? { assetPaths } : {}) }, 'arriere-plan'));
}

// Applique l'effet dès qu'une piste est disponible ou que le choix change
export function useAppliquer(piste, valeur, opts) {
  const [erreur, setErreur] = useState('');
  useEffect(() => {
    let annule = false;
    if (!piste) return undefined;
    appliquer(piste, valeur, opts).then(() => !annule && setErreur('')).catch((e) => {
      if (!annule) setErreur('Effet de caméra impossible sur cet appareil.');
      console.warn("Effet de caméra", e);
    });
    return () => { annule = true; };
  }, [piste, valeur, opts]);
  return erreur;
}
