// Appels à l'API (même origine : /api). Le cookie de session est envoyé automatiquement.

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function request(method, path, body) {
  const res = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let data = null;
  const text = await res.text();
  if (text) {
    try { data = JSON.parse(text); } catch { data = text; }
  }
  if (!res.ok) {
    let msg = 'Une erreur est survenue.';
    if (data && typeof data.detail === 'string') msg = data.detail;
    else if (data && Array.isArray(data.detail)) msg = 'Certains champs sont invalides : ' + data.detail.map((d) => d.loc?.slice(-1)[0]).join(', ');
    throw new ApiError(res.status, msg);
  }
  return data;
}

export const api = {
  get: (p) => request('GET', p),
  post: (p, b = {}) => request('POST', p, b),
  patch: (p, b) => request('PATCH', p, b),
  put: (p, b) => request('PUT', p, b),
  del: (p) => request('DELETE', p),
  // envoi de fichier (multipart) : formulaire déjà rempli
  upload: async (p, form) => {
    const res = await fetch(p, { method: 'POST', credentials: 'same-origin', body: form });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new ApiError(res.status, (data && typeof data.detail === 'string' && data.detail) || 'Envoi impossible.');
    return data;
  },
};

export const taille = (o) => (o == null ? '' : o < 1024 * 1024 ? `${Math.max(1, Math.round(o / 1024))} Ko`
  : o < 1024 ** 3 ? `${(o / 1024 / 1024).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Mo`
    : `${(o / 1024 ** 3).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Go`);

const DATE = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' });
const SHORT = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const TIME = new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit' });
const JOUR = new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', month: 'short' });

export const fmt = {
  date: (iso) => (iso ? DATE.format(new Date(iso)) : ''),
  short: (iso) => (iso ? SHORT.format(new Date(iso)) : ''),
  time: (iso) => (iso ? TIME.format(new Date(iso)) : ''),
  duree: (min) => (min == null ? '' : min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, '0')}`),
  depuis: (iso) => {
    if (!iso) return '';
    const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
    return m < 60 ? `Depuis ${m} min` : `Depuis ${fmt.duree(m)}`;
  },
  // « lun. 5 janv. · 09:00 », et avec une durée « … · 09:00 à 10:00 »
  jourHeure: (iso, dureeMin) => {
    if (!iso) return '';
    const d = new Date(iso);
    const fin = dureeMin ? ` à ${TIME.format(new Date(d.getTime() + dureeMin * 60000))}` : '';
    return `${JOUR.format(d)} · ${TIME.format(d)}${fin}`;
  },
  // « depuis 12 min », « depuis 1 h 04 »
  ecoule: (iso) => {
    if (!iso) return '';
    const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
    return `depuis ${fmt.duree(m)}`;
  },
  relatif: (iso) => {
    if (!iso) return 'Jamais';
    const d = new Date(iso);
    const today = new Date();
    const y = new Date(); y.setDate(today.getDate() - 1);
    if (d.toDateString() === today.toDateString()) return `Aujourd’hui, ${TIME.format(d)}`;
    if (d.toDateString() === y.toDateString()) return `Hier, ${TIME.format(d)}`;
    return SHORT.format(d);
  },
};

export const ROLE_LABEL = { membre: 'Membre', organisateur: 'Organisateur', formateur: 'Formateur', admin: 'Administrateur' };

export function initials(text = '') {
  return text.replace(/[.@]/g, ' ').split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join('').toUpperCase() || '?';
}

const COLORS = ['#C25700', '#2F80ED', '#669933', '#8A5CC2', '#B7791F', '#3D7A8C'];
export function colorFor(text = '') {
  let h = 0;
  for (const c of text) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return COLORS[h % COLORS.length];
}

// datetime-local (heure du poste) <-> ISO UTC
export function toLocalInput(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
export const fromLocalInput = (v) => (v ? new Date(v).toISOString() : null);
