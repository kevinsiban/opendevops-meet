import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

// Boîte de confirmation aux couleurs d'OpenDevOps, à la place de window.confirm.
// Usage : const confirm = useConfirm();
//         if (await confirm({ titre, message, confirmer: 'Supprimer', danger: true })) { ... }

const ConfirmContext = createContext(null);

const ICONES = {
  danger: <path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />,
  info: <path d="M12 16v-4M12 8h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z" />,
};

function ConfirmDialog({ opts, onClose }) {
  const panel = useRef(null);
  const confirmBtn = useRef(null);
  const cancelBtn = useRef(null);
  const danger = Boolean(opts.danger);

  useEffect(() => {
    const previous = document.activeElement;
    (danger ? cancelBtn : confirmBtn).current?.focus();
    const onKey = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); onClose(false); }
      if (e.key === 'Tab') {
        // garder le focus dans la boîte
        const items = panel.current.querySelectorAll('button');
        const first = items[0];
        const last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('keydown', onKey); previous?.focus?.(); };
  }, [danger, onClose]);

  return createPortal(
    <div className="dlg-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose(false)}>
      <div className="dlg" role="alertdialog" aria-modal="true" aria-labelledby="dlg-titre" aria-describedby="dlg-message" ref={panel}>
        <div className={`dlg-icone ${danger ? 'danger' : ''}`} aria-hidden="true">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            {ICONES[danger ? 'danger' : 'info']}
          </svg>
        </div>
        <div className="dlg-texte">
          <h2 id="dlg-titre">{opts.titre}</h2>
          {opts.message && <p id="dlg-message">{opts.message}</p>}
        </div>
        <div className="dlg-actions">
          <button ref={cancelBtn} className="btn" onClick={() => onClose(false)}>{opts.annuler || 'Annuler'}</button>
          <button ref={confirmBtn} className={`btn ${danger ? 'danger-plein' : 'primary'}`} onClick={() => onClose(true)}>
            {opts.confirmer || 'Confirmer'}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

export function ConfirmProvider({ children }) {
  const [state, setState] = useState(null); // { opts, resolve }

  const confirm = useCallback((opts) => new Promise((resolve) => setState({ opts, resolve })), []);
  const close = useCallback((ok) => {
    setState((s) => { s?.resolve(ok); return null; });
  }, []);

  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      {state && <ConfirmDialog opts={state.opts} onClose={close} />}
    </ConfirmContext.Provider>
  );
}

export const useConfirm = () => useContext(ConfirmContext);
