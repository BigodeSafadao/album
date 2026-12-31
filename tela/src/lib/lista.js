// Uma lista em ordem fixa (ex.: episódios de uma série) com a mesma "cara" da linha do tempo,
// para o visualizador andar entre os itens com ← → do mesmo jeito.
export function criarLista(itens, extras = {}) {
  const CHAVE = "lista";
  const lista = {
    sequencia: true,               // o visualizador passa para o próximo episódio sozinho
    item: (chave, i) => (chave === CHAVE ? itens[i] || null : null),
    localizar: (id) => { const i = itens.findIndex((it) => it[0] === id); return i >= 0 ? { chave: CHAVE, i } : null; },
    vizinho: async (chave, i, passo) => { const j = i + passo; return j >= 0 && j < itens.length ? { chave: CHAVE, i: j } : null; },
    revelar: () => {}, focar: () => {}, recarregar: () => {}, atualizar: () => {},
    ids: () => [], temSelecao: () => false, limparSelecao: () => {}, selecaoFavorita: () => false,
    rotulo: (id) => { const it = itens.find((x) => x[0] === id); return it ? it[8] : ""; },
    ...extras,
  };
  return Object.assign(new ListaFixa(), lista);
}
class ListaFixa {}
