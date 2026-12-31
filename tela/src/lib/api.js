// Conversa com o motor do app (Regra 10: a tela só fala pela API).

// Motor fechado (a janela preta foi fechada, o PC suspendeu...): avisa a tela uma vez, em vez de "Failed to fetch".
function motorFora() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event("motor-fora"));
  const e = new Error("O motor do app está fechado. Abra o Álbum de novo.");
  e.motorFora = true;
  return e;
}

export async function api(url, opcoes) {
  let r;
  try { r = await fetch(url, opcoes); } catch (e) {
    if (e && e.name === "AbortError") throw e;
    throw motorFora();
  }
  if (!r.ok) {
    let m = r.statusText, dados = null;
    try { m = (await r.json()).detail || m; } catch (e) {}
    if (m && typeof m === "object") { dados = m; m = m.mensagem || JSON.stringify(m); }
    const erro = new Error(m); erro.status = r.status; erro.dados = dados; throw erro;
  }
  return r.json();
}

const comCorpo = (metodo) => (url, corpo) =>
  api(url, { method: metodo, headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo || {}) });

export const post = comCorpo("POST");
export const patch = comCorpo("PATCH");
export const put = comCorpo("PUT");
export const apagar = (url) => api(url, { method: "DELETE" });

export const miniatura = (id, tamanho) => `/api/midias/${id}/miniatura${tamanho === "p" ? "?tamanho=p" : ""}`;
