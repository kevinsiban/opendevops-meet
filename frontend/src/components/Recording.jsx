import { fmt } from '../api.js';

export function taille(octets) {
  if (!octets) return '';
  return octets >= 1e9 ? `${(octets / 1e9).toFixed(1).replace('.', ',')} Go` : `${Math.max(1, Math.round(octets / 1e6))} Mo`;
}

// Une ligne d'enregistrement : téléchargement tant que la durée de conservation n'est pas passée.
export function RecordingLine({ r, compact = false }) {
  const quand = `${fmt.short(r.debut)}${r.fin ? ` – ${fmt.time(r.fin)}` : ''}`;
  let etat;
  if (r.disponible) etat = <a href={r.lien} style={{ fontWeight: 600 }}>Télécharger · {taille(r.taille)}</a>;
  else if (r.statut === 'en_cours') etat = <span className="badge rec">Enregistrement en cours</span>;
  else if (r.statut === 'expire') etat = <span className="muted">Supprimé (conservation de 7 jours passée)</span>;
  else etat = <span style={{ color: '#C62828' }}>Échec de l’enregistrement</span>;
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'center', fontSize: 13 }}>
      {!compact && <span className="muted">{quand}</span>}
      <span style={{ textAlign: 'right' }}>{etat}
        {r.disponible && <span className="help" style={{ display: 'block' }}>jusqu’au {fmt.short(r.expire_le)}</span>}
      </span>
    </div>
  );
}
