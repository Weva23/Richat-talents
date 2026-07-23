// translate-i18n.mjs
// Usage: node translate-i18n.mjs
//
// Lit ./locales/fr.json, traduit récursivement chaque valeur string via
// une instance LibreTranslate self-hosted, et écrit des BROUILLONS
// ./locales/en.draft.json et ./locales/ar.draft.json.
//
// IMPORTANT : ce sont des brouillons. Relis-les avant de merger dans
// en.json / ar.json — la précision "flanche parfois" (documenté par le
// projet lui-même), surtout sur le vocabulaire métier (GED, appels
// d'offres, matchings...).

import fs from "node:fs/promises";

const LIBRETRANSLATE_URL = "http://localhost:5000/translate";
const SOURCE_FILE = "./src/locales/fr.json";
const TARGETS = [
  { code: "en", outFile: "./src/locales/en.draft.json" },
  { code: "ar", outFile: "./src/locales/ar.draft.json" },
];

// Aplatit un objet imbriqué en paires { "admin.sidebar.dashboard": "Dashboard" }
function flatten(obj, prefix = "", out = {}) {
  for (const [key, value] of Object.entries(obj)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") {
      out[path] = value;
    } else if (value && typeof value === "object") {
      flatten(value, path, out);
    }
  }
  return out;
}

// Reconstruit un objet imbriqué à partir des paires aplaties
function unflatten(flat) {
  const out = {};
  for (const [path, value] of Object.entries(flat)) {
    const parts = path.split(".");
    let cursor = out;
    for (let i = 0; i < parts.length - 1; i++) {
      cursor[parts[i]] = cursor[parts[i]] || {};
      cursor = cursor[parts[i]];
    }
    cursor[parts[parts.length - 1]] = value;
  }
  return out;
}

// Protège les interpolations i18next ({{time}}, {{email}}...) pendant la
// traduction en les remplaçant par des jetons neutres, puis les restaure.
function protectPlaceholders(text) {
  const placeholders = [];
  const protectedText = text.replace(/\{\{.*?\}\}/g, (match) => {
    placeholders.push(match);
    return `__PH${placeholders.length - 1}__`;
  });
  return { protectedText, placeholders };
}

function restorePlaceholders(text, placeholders) {
  return placeholders.reduce(
    (acc, ph, i) => acc.replace(`__PH${i}__`, ph),
    text
  );
}

async function translateBatch(texts, target) {
  const res = await fetch(LIBRETRANSLATE_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      q: texts,
      source: "fr",
      target,
      format: "text",
    }),
  });

  if (!res.ok) {
    throw new Error(`LibreTranslate a répondu ${res.status}: ${await res.text()}`);
  }

  const data = await res.json();
  // L'API renvoie translatedText en string si q était une string,
  // ou en array si q était un array.
  return Array.isArray(data.translatedText) ? data.translatedText : [data.translatedText];
}

async function main() {
  const raw = await fs.readFile(SOURCE_FILE, "utf-8");
  const fr = JSON.parse(raw);
  const flat = flatten(fr);
  const keys = Object.keys(flat);

  console.log(`${keys.length} clés à traduire depuis ${SOURCE_FILE}`);

  for (const { code, outFile } of TARGETS) {
    console.log(`\n→ Traduction vers "${code}"...`);
    const translatedFlat = {};

    // Batches de 50 pour éviter de surcharger le serveur local
    const batchSize = 50;
    for (let i = 0; i < keys.length; i += batchSize) {
      const batchKeys = keys.slice(i, i + batchSize);
      const prepared = batchKeys.map((k) => protectPlaceholders(flat[k]));
      const texts = prepared.map((p) => p.protectedText);

      const translated = await translateBatch(texts, code);

      batchKeys.forEach((k, idx) => {
        translatedFlat[k] = restorePlaceholders(
          translated[idx],
          prepared[idx].placeholders
        );
      });

      console.log(`  ${Math.min(i + batchSize, keys.length)}/${keys.length}`);
    }

    const nested = unflatten(translatedFlat);
    await fs.writeFile(outFile, JSON.stringify(nested, null, 2), "utf-8");
    console.log(`  ✓ Brouillon écrit : ${outFile}`);
  }

  console.log("\n⚠️  Ce sont des BROUILLONS. Relis-les avant de merger dans en.json/ar.json.");
}

main().catch((err) => {
  console.error("Échec :", err.message);
  process.exit(1);
});
