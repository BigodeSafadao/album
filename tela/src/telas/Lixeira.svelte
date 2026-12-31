<script>
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, patch } from "../lib/api.js";
  import { app, avisar, excluirParaSempre } from "../lib/estado.svelte.js";
  import { numero, Prefs } from "../lib/util.js";

  // Ordem: pela data da foto (como em Fotos) ou "sai primeiro" (o que está há mais tempo na lixeira em cima).
  let ordem = $state(Prefs.ler("lixeira.ordem", "saida"));
  function mudarOrdem(e) { ordem = e.currentTarget.value; Prefs.gravar("lixeira.ordem", ordem); }

  // Depois de N dias na lixeira do app, os arquivos vão sozinhos para a Lixeira do Windows.
  let info = $state(null);
  $effect(() => { app.versaoDados; api("/api/lixeira/info").then((r) => (info = r)).catch(() => {}); });
  async function mudarDias(e) {
    try {
      info = await patch("/api/lixeira/info", { dias: +e.currentTarget.value });
      avisar(info.dias ? `Itens com mais de ${info.dias} dias na lixeira vão sozinhos para a Lixeira do Windows`
                       : "A lixeira não esvazia mais sozinha");
    } catch (erro) { avisar(erro.message); }
  }
</script>

<div class="cab-pagina">
  <h1>Lixeira</h1>
  <span class="sub">
    {#if info && info.dias}
      Depois de
      <select class="dias-lixeira" value={String(info.dias)} onchange={mudarDias} aria-label="Dias na lixeira">
        {#each [7, 15, 30, 60, 90] as d}<option value={String(d)}>{d} dias</option>{/each}
        <option value="0">nunca</option>
      </select>
      aqui, os arquivos vão sozinhos para a Lixeira do Windows (ainda dá para recuperar por lá).
      {#if info.esta_semana}<b class="aviso-lixeira">{numero(info.esta_semana)} {info.esta_semana === 1 ? "sai" : "saem"} nos próximos 7 dias.</b>{/if}
    {:else if info}
      Fica aqui até você restaurar ou
      <select class="dias-lixeira" value="0" onchange={mudarDias} aria-label="Dias na lixeira">
        <option value="0">nunca esvazia sozinha</option>
        {#each [7, 15, 30, 60, 90] as d}<option value={String(d)}>esvaziar após {d} dias</option>{/each}
      </select>
    {/if}
  </span>
  <span class="espaco"></span>
  <select class="dias-lixeira ordem-lixeira" value={ordem} onchange={mudarOrdem} aria-label="Ordem da lixeira" title="Ordem da lixeira">
    <option value="saida">Sai primeiro</option>
    <option value="">Data da foto</option>
  </select>
  <button class="btn perigo" onclick={() => excluirParaSempre([], null, true)}><Icone nome="excluirSempre" tamanho={20} />Esvaziar lixeira</button>
</div>
{#key ordem}
<Grade fonte="lixeira" {ordem} topo={64} ativa={!app.escolhendo} vazioTitulo="A lixeira está vazia"
       vazioTexto="Fotos mandadas para a lixeira aparecem aqui. Depois do prazo (ou com “Excluir para sempre”), os arquivos vão para a Lixeira do Windows." />
{/key}
