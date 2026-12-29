// Fichiers du flou et des arrière-plans (MediaPipe), servis par Meet au lieu de serveurs extérieurs :
// - le moteur WebAssembly, copié depuis node_modules ;
// - le modèle « selfie segmenter », téléchargé une fois (s'il manque, l'interface prend celui d'origine).
// Lancé avant « npm run build » et « npm run dev ».
import { copyFileSync, existsSync, mkdirSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const racine = join(dirname(fileURLToPath(import.meta.url)), '..');
const source = join(racine, 'node_modules', '@mediapipe', 'tasks-vision', 'wasm');
const cible = join(racine, 'public', 'mediapipe');
const MODELE = 'https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite';

mkdirSync(join(cible, 'wasm'), { recursive: true });
if (existsSync(source)) {
  for (const f of readdirSync(source)) copyFileSync(join(source, f), join(cible, 'wasm', f));
  console.log('mediapipe : moteur copié dans public/mediapipe/wasm');
} else {
  console.warn('mediapipe : node_modules/@mediapipe/tasks-vision absent (lancez npm ci)');
}

const modele = join(cible, 'selfie_segmenter.tflite');
if (!existsSync(modele)) {
  try {
    const r = await fetch(MODELE, { signal: AbortSignal.timeout(30000) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    writeFileSync(modele, Buffer.from(await r.arrayBuffer()));
    console.log('mediapipe : modèle téléchargé dans public/mediapipe');
  } catch (e) {
    console.warn(`mediapipe : modèle non téléchargé (${e.message}) ; le navigateur le prendra sur le serveur d'origine`);
  }
}
