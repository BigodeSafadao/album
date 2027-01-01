// Prévia guardada (IndexedDB do navegador do app): o que a tela mostrou da última vez — a linha do tempo, as
// pessoas, os momentos. Ao abrir o app, aparece na hora; logo depois chega o atual e substitui o que mudou.
// É só um atalho: se sumir (ou o usuário limpar o cache), o app busca tudo de novo normalmente.

const NOME = "album-previa", LOJA = "respostas", VERSAO = "v2:";
let bancoP = null;

function banco() {
  if (!bancoP) {
    bancoP = new Promise((ok) => {
      try {
        const r = indexedDB.open(NOME, 1);
        r.onupgradeneeded = () => r.result.createObjectStore(LOJA);
        r.onsuccess = () => ok(r.result);
        r.onerror = () => ok(null);
        r.onblocked = () => ok(null);
      } catch (e) { ok(null); }
    });
  }
  return bancoP;
}

function pedido(modo, fazer) {
  return banco().then((b) => new Promise((ok) => {
    if (!b) return ok(null);
    try {
      const t = b.transaction(LOJA, modo), r = fazer(t.objectStore(LOJA));
      t.oncomplete = () => ok(r ? r.result ?? null : true);
      t.onerror = t.onabort = () => ok(null);
    } catch (e) { ok(null); }
  }));
}

export const lerPrevia = (chave) => pedido("readonly", (s) => s.get(VERSAO + chave));
export const gravarPrevia = (chave, valor) => pedido("readwrite", (s) => s.put(valor, VERSAO + chave));
export const limparPrevia = () => pedido("readwrite", (s) => s.clear());

export async function tamanhoPrevia() {
  try { return (await navigator.storage.estimate()).usage || 0; } catch (e) { return 0; }
}

// GET com prévia: entrega o guardado na hora (se houver) e depois o atual. aplicar(dados, daPrevia).
export async function comPrevia(url, aplicar, buscar) {
  let entregou = false;
  const guardado = lerPrevia("api:" + url).then((p) => { if (p && !entregou) aplicar(p, true); });
  try {
    const r = await buscar(url);
    entregou = true;
    aplicar(r, false);
    gravarPrevia("api:" + url, r);
    return r;
  } catch (e) {
    await guardado;
    throw e;
  }
}
