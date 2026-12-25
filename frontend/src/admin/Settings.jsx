import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { useConfirm } from '../components/Dialog.jsx';

const Code = ({ children }) => <code style={{ fontFamily: 'ui-monospace, Menlo, Consolas, monospace' }}>{children}</code>;

export default function Settings() {
  const [s, setS] = useState(null);
  const [r, setR] = useState(null);
  const [err, setErr] = useState('');
  const [ok, setOk] = useState('');
  const confirm = useConfirm();

  useEffect(() => { api.get('/api/admin/settings').then((d) => { setS(d); setR(d.reglages); }).catch((e) => setErr(e.message)); }, []);
  const flash = (t) => { setOk(t); setErr(''); setTimeout(() => setOk(''), 4000); };

  const save = async () => {
    if (!(await confirm({ titre: 'Enregistrer les paramètres ?', message: 'Les nouvelles limites s’appliquent aux prochains salons et aux prochaines réunions démarrées.', confirmer: 'Enregistrer' }))) return;
    try { setR(await api.put('/api/admin/settings', { ...r })); flash('Paramètres enregistrés.'); } catch (e) { setErr(e.message); }
  };
  const testMail = async () => {
    if (!(await confirm({ titre: 'Envoyer un e-mail de test ?', message: s.smtp.actif ? 'Un e-mail de test sera envoyé à l’adresse de votre compte administrateur.' : 'L’envoi est désactivé : l’e-mail sera enregistré dans le dossier data/mails.', confirmer: 'Envoyer' }))) return;
    try { flash((await api.post('/api/admin/settings/test-email')).message); } catch (e) { setErr(e.message); }
  };

  if (!s) return err ? <div className="error">{err}</div> : <div className="waiting"><div className="spinner" /></div>;
  const num = (k) => ({ type: 'number', value: r[k], onChange: (e) => setR({ ...r, [k]: Number(e.target.value) }) });

  return (
    <>
      <div className="page-head">
        <div><h1>Paramètres du serveur</h1><p>Adresse, réseau et messagerie viennent du fichier <Code>{s.fichier}</Code> ; les clés ne sont jamais affichées en clair.</p></div>
        <button className="btn primary" onClick={save}>Enregistrer les modifications</button>
      </div>
      {err && <div className="error" role="alert">{err}</div>}
      {ok && <div className="notice" role="status">{ok}</div>}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: 20 }}>
        <section className="card">
          <div className="card-head"><h2>Serveur média</h2></div>
          <div className="field">Adresse publique<span className="readonly">{s.public_url}</span>
            <span className="help">Se change dans le fichier de configuration (clé <Code>public_url</Code>), puis redémarrage du service.</span></div>
          <div className="field">Clé d’API LiveKit<span className="readonly">{s.livekit.cle_api}</span>
            <span className="help">Clé et secret dans le fichier <Code>.env</Code> (LIVEKIT_API_KEY, LIVEKIT_API_SECRET).</span></div>
        </section>
        <section className="card">
          <h2>Réseau</h2>
          <div className="grid2">
            <div className="field">Port UDP média<span className="readonly">{s.livekit.port_udp}</span></div>
            <div className="field">Port TCP de secours<span className="readonly">{s.livekit.port_tcp}</span></div>
          </div>
          <p className="help" style={{ margin: 0 }}>Ces ports doivent être ouverts sur le pare-feu du serveur. Signalisation : <Code>{s.signalisation}</Code></p>
        </section>
        <section className="card">
          <h2>Limites</h2>
          <div className="grid3">
            <label className="field">Par salon<input min={2} max={500} {...num('max_participants_par_salon')} /></label>
            <label className="field">Réunions simultanées<input min={1} max={200} {...num('salons_simultanes')} /></label>
            <label className="field">Durée max. (heures)<input min={1} max={24} {...num('duree_max_heures')} /></label>
          </div>
          <label className="switch-row" style={{ borderTop: '1px solid #EFEDE7' }}>
            <span><b>Salle d’attente obligatoire pour les invités</b><span className="help">S’applique à tous les salons, même si l’organisateur l’a désactivée</span></span>
            <input type="checkbox" role="switch" checked={r.salle_attente_obligatoire} onChange={(e) => setR({ ...r, salle_attente_obligatoire: e.target.checked })} />
          </label>
        </section>
        <section className="card">
          <h2>E-mails</h2>
          <div className="grid2">
            <div className="field">Serveur d’envoi (SMTP)<span className="readonly">{s.smtp.serveur} · {s.smtp.securite}</span></div>
            <div className="field">Expéditeur<span className="readonly">{s.smtp.expediteur}</span></div>
          </div>
          <p className="help" style={{ margin: 0 }}>
            {s.smtp.actif
              ? <>Compte {s.smtp.compte} défini dans la section <Code>smtp</Code> du fichier de configuration. Mot de passe (fichier <Code>.env</Code>, SMTP_PASSWORD) : {s.smtp.mot_de_passe_defini ? 'défini' : 'non défini'}.</>
              : <>Envoi désactivé (<Code>smtp.enabled: false</Code>) : les e-mails sont enregistrés dans le dossier <Code>data/mails</Code>.</>}
          </p>
          <label className="field" style={{ borderTop: '1px solid #EFEDE7', paddingTop: 12 }}>Rappel aux invités (minutes avant le début, 0 = aucun)
            <input min={0} max={1440} {...num('rappel_minutes')} /></label>
          <button className="btn" style={{ alignSelf: 'flex-start' }} onClick={testMail}>Envoyer un e-mail de test</button>
        </section>
        <section className="card">
          <h2>Enregistrements</h2>
          <div className="grid3">
            <div className="field">Conservation<span className="readonly">{s.enregistrements.conservation_jours} jours</span></div>
            <div className="field">Stockés<span className="readonly">{s.enregistrements.nombre} · {String(s.enregistrements.taille_go).replace('.', ',')} Go</span></div>
            <div className="field">Espace libre<span className="readonly">{s.enregistrements.libre_go == null ? '—' : `${String(s.enregistrements.libre_go).replace('.', ',')} Go`}</span></div>
          </div>
          <p className="help" style={{ margin: 0 }}>Un enregistrement est téléchargeable par l’organisateur du salon et les administrateurs pendant {s.enregistrements.conservation_jours} jours, puis le fichier est supprimé du serveur. Durée réglable dans la section <Code>enregistrements</Code> du fichier de configuration, 7 jours au maximum.</p>
        </section>
      </div>
    </>
  );
}
