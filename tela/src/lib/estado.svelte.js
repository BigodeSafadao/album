// Estado compartilhado entre as telas (Svelte 5).
import { api, post } from "./api.js";

export const app = $state({
  rota: { tela: "fotos", id: null },
  grade: null,          // a linha do tempo da tela aberta (para atalhos e seleção)
  selecionados: 0,
  visor: null,          // { grade, chave, i }
  dialogo: null,        // { tipo: "album" | "confirmar" | "nome", ... }
  aviso: null,          // { texto, acao, rotulo }
  ajuda: false,
  motor: null,
  versao: "",
  atualizacao: null,    // v0.9.0: o que o motor sabe da versão nova (lido pelo aviso de atualização)
  nome: "Álbum",
  revisar: 0,           // quantas "Datas para revisar"
  exportarVideo: null,  // { fonte, ids, chave, titulo, subtitulo } — janela "Criar vídeo"
  escolherMusica: null, // { chave, titulo } — janela "Música deste momento"
  nomesMusicas: false,  // janela "Dar nome às músicas"
  apresentacao: null,   // { itens: [[id, video, w, h, dur]], titulo, subtitulo } — apresentação de slides aberta
  zoom: { nivel: 2, max: 4 },
  editor: null,         // { id, nome } — edição de foto aberta
  abrirDatas: false,    // Início → Momentos já com a janela "Datas especiais"
  colagem: null,        // { ids } — colagem aberta
  irNoMapa: null,       // { lat, lon } — abrir o mapa neste ponto
  versaoDados: 0,       // muda quando você organiza algo: as grades pedem tudo de novo
  novidades: 0,         // muda quando o motor lê fotos novas
  trancada: null,       // dentro da Pasta trancada: { vista, id } da lista aberta ("" = tudo, "lixeira", "minha"...)
  escolhendo: null,     // { albumId } quando o "Adicionar fotos" do álbum está aberto
});

export function dadosMudaram() { app.versaoDados++; }

let avisoTimer = null;
export function avisar(texto, opcoes = {}) {
  clearTimeout(avisoTimer);
  app.aviso = { texto, rotulo: opcoes.rotulo, acao: opcoes.acao };
  avisoTimer = setTimeout(() => (app.aviso = null), opcoes.ms || (opcoes.acao ? 6000 : 3500));
}

export function ir(caminho) { location.hash = "#/" + caminho; }

// Baixar: 1 mídia -> o original; várias -> ZIP feito na hora pelo app.
export async function baixarMidias(ids) {
  if (!ids.length) return;
  try {
    if (ids.length === 1) {
      const r = await fetch(`/api/midias/${ids[0]}/original`, { headers: { Range: "bytes=0-0" } });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Original indisponível.");
      location.href = `/api/midias/${ids[0]}/original?baixar=true`;
      return;
    }
    const p = await post("/api/baixar", { ids });
    avisar(`Preparando ${p.quantidade.toLocaleString("pt-BR")} itens para baixar…`);
    location.href = `/api/baixar/${p.codigo}`;
  } catch (e) { avisar(e.message, { ms: 6000 }); }
}

export async function mostrarNaPasta(id) {
  try { await post(`/api/midias/${id}/mostrar-na-pasta`); }
  catch (e) { avisar(e.message, { ms: 6000 }); }
}

const DESFAZER = { favoritar: "desfavoritar", desfavoritar: "favoritar", arquivar: "desarquivar",
                   desarquivar: "arquivar", lixeira: "restaurar", restaurar: "lixeira" };
const MENSAGENS = {
  favoritar: "Adicionado aos favoritos", desfavoritar: "Removido dos favoritos",
  arquivar: "Arquivado", desarquivar: "Voltou para Fotos",
  lixeira: "Movido para a lixeira", restaurar: "Restaurado",
};

// Favoritar, arquivar, lixeira... com "Desfazer" no aviso.
export async function acao(ids, nome, aoTerminar) {
  if (!ids.length) return;
  try {
    await post("/api/midias/acao", { ids, acao: nome });
    const qtd = ids.length > 1 ? ` (${ids.length.toLocaleString("pt-BR")} itens)` : "";
    avisar((nome === "lixeira" && app.rota.tela === "trancada" ? "Na lixeira da Pasta trancada" : MENSAGENS[nome]) + qtd, {
      rotulo: "Desfazer",
      acao: async () => { await post("/api/midias/acao", { ids, acao: DESFAZER[nome] }); dadosMudaram(); },
    });
    aoTerminar && aoTerminar();
    dadosMudaram();
  } catch (e) { avisar(e.message, { ms: 6000 }); }
}

// "Excluir para sempre": confere com o app, pergunta e só então manda para a Lixeira do Windows.
export async function excluirParaSempre(ids, aoTerminar, tudo) {
  const trancada = app.rota.tela === "trancada";
  try {
    const url = tudo ? "/api/lixeira/esvaziar" : "/api/lixeira/excluir";
    const plano = await post(url, { ids, trancada, confirmar: false });
    if (!plano.midias) { avisar("Nada para excluir."); return; }
    let texto = `${plano.midias.toLocaleString("pt-BR")} item(ns) — ${plano.arquivos.toLocaleString("pt-BR")} arquivo(s), contando cópias, vídeos de Live Photo e RAW — vão para a Lixeira do Windows. Dá para recuperar por lá enquanto ela não for esvaziada.`;
    const pastas = plano.por_pasta || [];
    if (pastas.length) {
      texto += `\n\nSai de: ${pastas.map(p => `${p.pasta} (${p.arquivos.toLocaleString("pt-BR")})`).join(", ")}.`;
      if (pastas.length > 1) texto += " Atenção: isso inclui as cópias guardadas nessas outras pastas.";
    }
    for (const f of plano.em_hd_desconectado) {
      texto += `\n\n${f.arquivos} arquivo(s) estão no HD "${f.unidade}", que está desconectado, e não serão apagados: esses itens continuam na lixeira do app até você ligar o HD e excluir de novo.`;
    }
    app.dialogo = {
      tipo: "confirmar", titulo: "Excluir para sempre?", texto, botao: "Excluir para sempre", perigo: true,
      aoConfirmar: async () => {
        const r = await post(url, { ids, trancada, confirmar: true });
        let msg = `${r.excluidas.toLocaleString("pt-BR")} item(ns) enviados para a Lixeira do Windows`;
        if (r.ficaram) msg += ` · ${r.ficaram} ficaram (HD desconectado ou erro)`;
        avisar(msg, { ms: 6000 });
        aoTerminar && aoTerminar();
        dadosMudaram();
      },
    };
  } catch (e) { avisar(e.message, { ms: 6000 }); }
}

export async function atualizarMotor() {
  try { app.motor = await api("/api/motor/estado"); }
  catch (e) { app.motor = { erro: true }; }
  return app.motor;
}

// Apresentação de slides de qualquer tela ("fonte") ou de uma lista de ids.
// chave: onde fica a música escolhida (padrão: a própria fonte, ex.: "momento:12").
export async function apresentar({ fonte = null, ids = null, titulo = "", subtitulo = "", chave = null }) {
  try {
    let itens;
    if (fonte) itens = await api(`/api/ids?fonte=${encodeURIComponent(fonte)}`);
    else itens = ids.map((i) => (Array.isArray(i) ? i : [i, 0, 0, 0, 0]));
    if (!itens.length) { avisar("Nada para mostrar."); return; }
    app.apresentacao = { itens, titulo, subtitulo, chave: chave || fonte };
  } catch (e) { avisar(e.message); }
}

// Vídeo MP4 de um momento/álbum/período/retrospectiva/seleção (com música), para mandar no WhatsApp.
export function criarVideo({ fonte = null, ids = null, chave = null, titulo = "", subtitulo = "" }) {
  app.exportarVideo = { fonte, ids, chave: chave || fonte, titulo, subtitulo };
}

export function escolherMusica({ chave, titulo = "" }) {
  app.escolherMusica = { chave, titulo };
}
