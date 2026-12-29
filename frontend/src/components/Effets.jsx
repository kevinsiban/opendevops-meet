// Choix de l'effet de caméra : vignettes dans l'aperçu, liste dans la réunion.
import { useLocalParticipant } from '@livekit/components-react';
import { Track } from 'livekit-client';
import { useEffect, useRef, useState } from 'react';
import { enregistrerImagePerso, useAppliquer } from '../effets.js';

function Vignette({ o }) {
  if (o.url) return <span className="effet-vig" style={{ backgroundImage: `url("${o.url}")` }} aria-hidden="true" />;
  if (o.valeur === 'flou-leger' || o.valeur === 'flou-fort') {
    return <span className={`effet-vig flou ${o.valeur === 'flou-fort' ? 'fort' : ''}`} aria-hidden="true"><i /></span>;
  }
  return (
    <span className="effet-vig aucun" aria-hidden="true">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="9" /><path d="M6 18L18 6" /></svg>
    </span>
  );
}

function AjoutImage({ effet, sombre }) {
  const input = useRef(null);
  const [err, setErr] = useState('');
  const choisir = async (e) => {
    const f = e.target.files?.[0];
    e.target.value = '';
    if (!f) return;
    try { await enregistrerImagePerso(f); setErr(''); effet.rafraichir(); effet.choisir('perso'); } catch (ex) { setErr(ex.message); }
  };
  return (
    <>
      <button type="button" className={`effet-opt ajout ${sombre ? 'sombre' : ''}`} onClick={() => input.current?.click()}>
        <span className="effet-vig ajout" aria-hidden="true">+</span><span>Mon image…</span>
      </button>
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={choisir} />
      {err && <span className="effet-err" role="alert">{err}</span>}
    </>
  );
}

// Grille de vignettes (aperçu avant d'entrer) ou liste (menu de la réunion)
export function ChoixEffet({ effet, sombre = false }) {
  if (effet.possible === false) {
    return <p className={`effet-indispo ${sombre ? 'sombre' : ''}`}>Effets indisponibles dans ce navigateur. Utilisez un navigateur récent basé sur Chromium (Chrome, Edge) pour flouter ou changer l’arrière-plan.</p>;
  }
  const libelle = (o) => (o.valeur && o.valeur === effet.defaut ? `${o.nom} · par défaut` : o.nom);
  return (
    <div className={`effets ${sombre ? 'sombre' : ''}`} role="radiogroup" aria-label="Effet de caméra">
      {effet.opts.map((o) => (
        <button key={o.valeur || 'aucun'} type="button" role="radio" aria-checked={effet.valeur === o.valeur}
          className={`effet-opt ${effet.valeur === o.valeur ? 'on' : ''} ${sombre ? 'sombre' : ''}`} onClick={() => effet.choisir(o.valeur)}>
          <Vignette o={o} /><span>{libelle(o)}</span>
        </button>
      ))}
      {effet.reglages.image_perso && <AjoutImage effet={effet} sombre={sombre} />}
    </div>
  );
}

// Dans la réunion : applique l'effet choisi à la caméra publiée
export function EffetCamera({ effet }) {
  const { localParticipant, cameraTrack } = useLocalParticipant();
  const [piste, setPiste] = useState(null);
  useEffect(() => {
    setPiste(cameraTrack?.track || localParticipant?.getTrackPublication(Track.Source.Camera)?.track || null);
  }, [cameraTrack, localParticipant]);
  useAppliquer(piste, effet.valeur, effet.opts);
  return null;
}
