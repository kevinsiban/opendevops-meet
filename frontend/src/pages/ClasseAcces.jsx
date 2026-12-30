// Apprenant : /c/:token (lien personnel reçu par e-mail), sans compte Meet. Le lien identifie l'apprenant
// et compte sa présence. Pour entrer dans une session : son code d'accès (dans les e-mails), ou une demande
// d'accès en salle d'attente, qu'un formateur accepte.
import { useEffect, useRef, useState } from 'react';
import { useParams } from 'react-router-dom';
import { api } from '../api.js';
import { Marque } from '../components/Layout.jsx';
import { Apercu, Fin, MeetingRoom, useAppareils } from '../components/Meeting.jsx';
import { useEffet } from '../effets.js';
import { VueApprenant } from './Classe.jsx';

export default function ClasseAcces() {
  const { token } = useParams();
  const [c, setC] = useState(null);
  const [err, setErr] = useState('');
  const [seance, setSeance] = useState(null);   // session choisie : écran avant d'entrer
  const [conn, setConn] = useState(null);
  const [choices, setChoices] = useState(null);
  const [fin, setFin] = useState(null);
  const [code, setCode] = useState('');
  const [attente, setAttente] = useState(null);  // { ticket } pendant la demande d'accès
  const sondage = useRef(null);
  const app = useAppareils({ micOff: true });
  const effet = useEffet({ cle: `classe-${token}`, defaut: seance?.arriere_plan || '', externe: true, attendre: !seance });

  const charger = () => api.get(`/api/acces-classe/${token}`).then(setC).catch((e) => setErr(e.message));
  useEffect(() => {
    charger();
    const t = setInterval(() => { if (!conn) charger(); }, 20000);
    return () => clearInterval(t);
  }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  const admis = (r) => { setAttente(null); setChoices(app.choix(c.moi.nom)); setConn(r); };
  // demande d'accès sans code : on attend la décision du formateur
  useEffect(() => {
    if (!attente) return undefined;
    const tour = async () => {
      try {
        const r = await api.get(`/api/acces-classe/${token}/demande/${attente.ticket}`);
        if (r.statut === 'admis') admis(r);
        else if (r.statut === 'refuse') { setAttente(null); setErr('Le formateur n’a pas accepté votre demande, ou la session est terminée.'); }
        else sondage.current = setTimeout(tour, 2500);
      } catch (ex) { setAttente(null); setErr(ex.message); }
    };
    sondage.current = setTimeout(tour, 2500);
    return () => clearTimeout(sondage.current);
  }, [attente]); // eslint-disable-line react-hooks/exhaustive-deps

  const entrer = async (e, sansCode = false) => {
    e?.preventDefault();
    setErr('');
    try {
      const r = await api.post(`/api/acces-classe/${token}/seances/${seance.id}/rejoindre`, { code: sansCode ? '' : code });
      if (r.statut === 'attente') setAttente(r); else admis(r);
    } catch (ex) { setErr(ex.message); }
  };

  if (err && !c) {
    return (
      <div className="prejoin-page"><header className="topbar simple"><Marque /></header>
        <main className="fin"><section className="fin-carte"><h1>Lien non valable</h1><p>{err}</p><p className="muted">Demandez un nouveau lien à votre formateur.</p></section></main></div>
    );
  }
  if (!c) return <div className="waiting"><div className="spinner" /></div>;
  const titre = seance ? `${c.nom} · session ${seance.numero}` : c.nom;
  if (fin) {
    return <Fin info={fin} titre={titre} organisateur={c.formateur} invite
      rejoindre={fin.raison !== 'terminee' ? () => { setFin(null); entrer(null, !code); } : null}
      actions={<button className="btn grand" onClick={() => { setFin(null); setSeance(null); charger(); }}>Retour à ma classe</button>} />;
  }
  if (conn && choices) {
    return <MeetingRoom conn={conn} title={titre} roomId={seance.id} manage={false} choices={choices} depuis={conn.salon?.en_cours_depuis}
      effet={effet} onLeave={(i) => { setConn(null); setFin(i); charger(); }} />;
  }
  if (seance) {
    return (
      <div className="prejoin-page">
        <header className="topbar simple"><Marque /><button className="btn" onClick={() => setSeance(null)}>Ma classe</button></header>
        <main className="prejoin">
          <Apercu app={app} nom={c.moi.nom} effet={effet} />
          <form className="prejoin-carte" onSubmit={entrer}>
            {err && <div className="error" role="alert">{err}</div>}
            <div className="prejoin-tete">
              <span className="eyebrow">Classe virtuelle</span>
              <h1>{titre}</h1>
              <p>Formateur : {c.formateur}</p>
            </div>
            <div className="field">Vous entrez sous le nom<span className="readonly">{c.moi.nom}</span></div>
            {attente ? (
              <div className="notice" role="status">
                <b>Demande envoyée au formateur.</b> Restez sur cette page : vous entrerez dès qu’il aura accepté.
                <div style={{ marginTop: 8 }}><button type="button" className="btn small" onClick={() => setAttente(null)}>Annuler la demande</button></div>
              </div>
            ) : <>
              <label className="field">Code d’accès de la session
                <input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)}
                  placeholder="dans vos e-mails de la session" maxLength={20} />
              </label>
              <button className="btn primary block grand" disabled={!code.trim()}>Rejoindre la session</button>
              <button type="button" className="btn block" onClick={() => entrer(null, true)}>Je n’ai pas le code : demander l’accès au formateur</button>
            </>}
            <p className="help">Mode cours : votre micro et votre caméra restent coupés. Levez la main pour demander la parole.</p>
          </form>
        </main>
      </div>
    );
  }
  return (
    <div>
      <header className="topbar simple"><Marque /><span className="small muted">{c.moi.nom} · lien personnel</span></header>
      {err && <div className="page"><div className="error">{err}</div></div>}
      <VueApprenant c={c} rejoindre={(s) => setSeance(s)} />
    </div>
  );
}
