// O que dá para fazer com as fotos selecionadas (barra de seleção e atalhos).
import { post } from "./api.js";
import { acao, app, apresentar, avisar, baixarMidias, criarVideo, dadosMudaram, excluirParaSempre, mostrarNaPasta } from "./estado.svelte.js";

function limpar() { app.grade && app.grade.limparSelecao(); }

export function comSelecao(nome) {
  const g = app.grade;
  if (!g) return;
  const ids = g.ids();
  if (!ids.length) return;
  const tela = app.rota.tela;
  switch (nome) {
    case "favoritar": return acao(ids, g.selecaoFavorita() ? "desfavoritar" : "favoritar", limpar);
    case "arquivar": return acao(ids, tela === "arquivo" ? "desarquivar" : "arquivar", limpar);
    case "lixeira":
      if (tela === "lixeira" || (tela === "trancada" && app.trancada && app.trancada.vista === "lixeira")) return excluirParaSempre(ids, limpar);
      return acao(ids, "lixeira", limpar);
    case "restaurar": return acao(ids, "restaurar", limpar);
    case "excluir": return excluirParaSempre(ids, limpar);
    case "album": app.dialogo = { tipo: "album", ids, aoTerminar: limpar }; return;
    case "marcador": app.dialogo = { tipo: "marcador", ids, aoTerminar: limpar }; return;
    case "item": app.dialogo = { tipo: "item", ids, aoTerminar: limpar }; return;
    case "item-sim": return responderItem(ids, true);
    case "item-nao": return responderItem(ids, false);
    case "item-talvez": return responderItem(ids, null);
    case "pessoa": app.dialogo = { tipo: "pessoa", ids, aoTerminar: limpar }; return;
    case "pessoa-outra": app.dialogo = { tipo: "pessoa", ids, tirarDe: +app.rota.id, aoTerminar: limpar }; return;
    case "pessoa-nao": return naoEhPessoa(ids);
    case "data": app.dialogo = { tipo: "data", ids, aoTerminar: limpar }; return;
    case "lugar": app.dialogo = { tipo: "lugar", ids, aoTerminar: limpar }; return;
    case "colagem": app.colagem = { ids, aoTerminar: limpar }; return;
    case "remover-marcador": return removerDoMarcador(ids);
    case "trancar": return moverParaTrancada(ids, limpar);
    case "slides": return apresentar({ ids, titulo: "" });
    case "video": return criarVideo({ ids, titulo: "" });
    case "pasta-trancada": app.dialogo = { tipo: "pasta-trancada", ids, aoTerminar: limpar }; return;
    case "intima-sim": return corrigirTrancada(ids, true, limpar);
    case "intima-nao": return corrigirTrancada(ids, false, limpar);
    case "nao-e-daqui": return naoEhDestaPasta(ids);
    case "destrancar": return tirarDaTrancada(ids, limpar);
    case "baixar": return baixarMidias(ids);
    case "pasta": if (ids.length === 1) mostrarNaPasta(ids[0]); return;
    case "remover-do-album": return removerDoAlbum(ids);
    case "capa": return usarComoCapa(ids[0]);
  }
}

async function responderItem(ids, sim) {
  const rota = `/api/itens/${app.rota.id}/responder`;
  try {
    await post(rota, sim === null ? { ids, talvez: true } : { ids, sim });
    limpar(); dadosMudaram();
    avisar(sim === null ? `Guardado em “Em dúvida” (${ids.length})` : sim ? `Confirmado (${ids.length})` : `Não é (${ids.length}): o app vai evitar parecidas`, {
      rotulo: "Desfazer", acao: async () => { await post(rota, { ids, sim: null }); dadosMudaram(); },
    });
  } catch (e) { avisar(e.message); }
}

async function naoEhPessoa(ids) {
  const rota = `/api/pessoas/${app.rota.id}/fotos`;
  try {
    await post(rota, { ids, sim: false });
    limpar(); dadosMudaram();
    avisar(`Não é (${ids.length}): a IA não põe mais esses rostos aqui`, {
      rotulo: "Desfazer", acao: async () => { await post(rota, { ids, sim: true }); dadosMudaram(); },
    });
  } catch (e) { avisar(e.message); }
}

async function removerDoAlbum(ids) {
  const id = app.rota.id;
  try {
    await post(`/api/albuns/${id}/remover`, { ids });
    limpar(); dadosMudaram();
    avisar(`Removido do álbum (${ids.length})`, {
      rotulo: "Desfazer", acao: async () => { await post(`/api/albuns/${id}/adicionar`, { ids }); dadosMudaram(); },
    });
  } catch (e) { avisar(e.message); }
}

async function usarComoCapa(midiaId) {
  try {
    await fetch(`/api/albuns/${app.rota.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ capa_midia_id: midiaId }) });
    limpar(); dadosMudaram(); avisar("Capa do álbum alterada");
  } catch (e) { avisar(e.message); }
}

async function removerDoMarcador(ids) {
  const id = app.rota.id;
  try {
    await post(`/api/marcadores/${id}/remover`, { ids });
    limpar(); dadosMudaram();
    avisar(`Marcador tirado (${ids.length})`);
  } catch (e) { avisar(e.message); }
}

// Pasta trancada: some de todo o app (o arquivo fica no mesmo lugar do HD).
export async function moverParaTrancada(ids, aoTerminar) {
  try {
    const st = await (await fetch("/api/trancada/estado")).json();
    if (!st.tem_senha) {
      avisar("Primeiro crie a senha da pasta trancada.", { rotulo: "Criar senha", acao: () => { location.hash = "#/trancada"; } });
      return;
    }
    app.dialogo = {
      tipo: "confirmar", titulo: `Mover ${ids.length > 1 ? ids.length.toLocaleString("pt-BR") + " itens" : "para a pasta trancada"}?`,
      texto: "Somem de Fotos, álbuns, pastas e marcadores, e só aparecem na Pasta trancada, com a senha.\n\nO arquivo continua no mesmo lugar do HD.",
      botao: "Mover",
      aoConfirmar: async () => {
        await post("/api/trancada/mover", { ids });
        aoTerminar && aoTerminar(); dadosMudaram();
        avisar(`Movido para a pasta trancada (${ids.length.toLocaleString("pt-BR")})`);
      },
    };
  } catch (e) { avisar(e.message); }
}

// Ensina a IA sem sair da Pasta trancada. "Não é" também devolve para Fotos.
export async function corrigirTrancada(ids, sim, aoTerminar) {
  try {
    const r = await post("/api/trancada/corrigir", { ids, sim }), n = ids.length.toLocaleString("pt-BR");
    aoTerminar && aoTerminar(); dadosMudaram();
    avisar(sim ? `Confirmado (${n}): continua guardado` : `Não é íntimo (${n}): voltou para Fotos, e a IA aprende`, {
      ms: 8000, rotulo: "Desfazer", acao: async () => { await post("/api/trancada/corrigir", { ids, sim: null, da_ia: r.da_ia }); dadosMudaram(); } });
  } catch (e) { avisar(e.message); }
}

async function naoEhDestaPasta(ids) {
  const rota = `/api/trancada/pastas/${app.trancada.id}/itens`;
  try {
    await post(rota, { ids, sim: false });
    limpar(); dadosMudaram();
    avisar(`Saiu desta pasta (${ids.length.toLocaleString("pt-BR")}), mas continua na Pasta trancada`, {
      rotulo: "Desfazer", acao: async () => { await post(rota, { ids, sim: true }); dadosMudaram(); } });
  } catch (e) { avisar(e.message); }
}

async function tirarDaTrancada(ids, aoTerminar) {
  try {
    await post("/api/trancada/tirar", { ids });
    aoTerminar && aoTerminar(); dadosMudaram();
    avisar(`Voltou para Fotos (${ids.length.toLocaleString("pt-BR")})`);
  } catch (e) { avisar(e.message); }
}
