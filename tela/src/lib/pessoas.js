// Remover uma pessoa da lista (desconhecidos que aparecem no fundo das fotos). Ela continua guardada como
// "removida": rostos parecidos que a IA achar depois caem nela e também não aparecem. Dá para desfazer.
import { patch } from "./api.js";
import { avisar, dadosMudaram } from "./estado.svelte.js";

export async function removerPessoa(p, depois) {
  try {
    await patch(`/api/pessoas/${p.id}`, { oculta: true });
    dadosMudaram();
    depois && depois();
    avisar(p.nome ? `${p.nome} saiu da lista de pessoas` : "Removida da lista de pessoas", {
      rotulo: "Desfazer", ms: 8000,
      acao: async () => { await patch(`/api/pessoas/${p.id}`, { oculta: false }); dadosMudaram(); depois && depois(); },
    });
  } catch (e) { avisar(e.message); }
}
