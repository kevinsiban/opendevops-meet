import { useEffect, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api } from '../api.js';
import { useAuth } from '../auth.jsx';
import { Logo } from '../components/Layout.jsx';

function Hero() {
  return (
    <section className="hero">
      <Logo height={32} />
      <div>
        <h1>Vos réunions,<br />sur vos serveurs.</h1>
        <p>Visioconférence interne d’OpenDevOps : salons permanents ou programmés, invités par lien, salle d’attente et modération. Le son et la vidéo ne passent que par nos serveurs.</p>
      </div>
      <p className="small">OpenDevOps Meet</p>
    </section>
  );
}

export function Login() {
  const { login, user } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [ident, setIdent] = useState('');
  const [pw, setPw] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const suite = params.get('suite') || '/';

  useEffect(() => { if (user) nav(suite, { replace: true }); }, [user, nav, suite]);

  const submit = async (e) => {
    e.preventDefault();
    setErr(''); setBusy(true);
    try {
      await login(ident, pw);
      nav(suite, { replace: true });
    } catch (ex) { setErr(ex.message); } finally { setBusy(false); }
  };

  return (
    <div className="auth">
      <Hero />
      <div className="form">
        <form onSubmit={submit}>
          <div>
            <h1 style={{ fontSize: 26 }}>Connexion</h1>
            <p className="muted" style={{ margin: '6px 0 0' }}>Réservée aux membres d’OpenDevOps.</p>
          </div>
          {err && <div className="error" role="alert">{err}</div>}
          <label className="field">Identifiant ou adresse e-mail
            <input autoComplete="username" value={ident} onChange={(e) => setIdent(e.target.value)} required autoFocus />
          </label>
          <label className="field">Mot de passe
            <input type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} required />
          </label>
          <button className="btn primary block" disabled={busy}>{busy ? 'Connexion…' : 'Se connecter'}</button>
          <p className="help">Vous avez reçu un lien d’invitation ? Ouvrez-le directement : aucun compte n’est nécessaire. Mot de passe oublié : demandez un nouveau lien à un administrateur.</p>
        </form>
      </div>
    </div>
  );
}

export function Activate() {
  const { token } = useParams();
  const { setUser } = useAuth();
  const nav = useNavigate();
  const [info, setInfo] = useState(null);
  const [err, setErr] = useState('');
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');

  useEffect(() => {
    api.get(`/api/auth/activation/${token}`).then(setInfo).catch((e) => setErr(e.message));
  }, [token]);

  const submit = async (e) => {
    e.preventDefault();
    if (pw !== pw2) { setErr('Les deux mots de passe diffèrent.'); return; }
    try {
      setUser(await api.post(`/api/auth/activation/${token}`, { mot_de_passe: pw }));
      nav('/', { replace: true });
    } catch (ex) { setErr(ex.message); }
  };

  return (
    <div className="auth">
      <Hero />
      <div className="form">
        <form onSubmit={submit}>
          <h1 style={{ fontSize: 26 }}>Choisir mon mot de passe</h1>
          {info && <p className="muted" style={{ margin: 0 }}>Bonjour {info.nom}. Votre identifiant : <b>{info.identifiant}</b></p>}
          {err && <div className="error" role="alert">{err}</div>}
          {info && <>
            <label className="field">Nouveau mot de passe
              <input type="password" autoComplete="new-password" minLength={10} value={pw} onChange={(e) => setPw(e.target.value)} required />
              <span className="help">10 caractères minimum.</span>
            </label>
            <label className="field">Confirmation
              <input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required />
            </label>
            <button className="btn primary block">Activer mon compte</button>
          </>}
        </form>
      </div>
    </div>
  );
}
