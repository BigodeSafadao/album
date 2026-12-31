<script>
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, apagar, patch } from "../lib/api.js";
  import { app, avisar, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let { id } = $props();
  let marcador = $state(null);
  let nome = $state("");
  async function carregar() {
    try {
      marcador = (await api("/api/marcadores")).find((m) => m.id === +id);
      if (!marcador) { avisar("Marcador não encontrado."); ir("marcadores"); return; }
      nome = marcador.nome;
    } catch (e) { avisar(e.message); }
  }
  $effect(() => { app.versaoDados; id; carregar(); });

  async function renomear() {
    if (!marcador || !nome.trim() || nome.trim() === marcador.nome) { nome = marcador ? marcador.nome : nome; return; }
    try { await patch(`/api/marcadores/${id}`, { nome }); marcador.nome = nome.trim(); }
    catch (e) { avisar(e.message); nome = marcador.nome; }
  }
  function apagarMarcador() {
    app.dialogo = {
      tipo: "confirmar", titulo: `Apagar o marcador "${marcador.nome}"?`, botao: "Apagar marcador", perigo: true,
      texto: "Só a etiqueta é apagada. As fotos continuam no app e no seu HD.",
      aoConfirmar: async () => { await apagar(`/api/marcadores/${id}`); avisar("Marcador apagado"); ir("marcadores"); },
    };
  }
</script>

<div class="cab-pagina">
  <button class="icone" title="Voltar para Marcadores" onclick={() => ir("marcadores")}><Icone nome="voltar" /></button>
  <Icone nome="marcador" />
  <input class="titulo-editavel" bind:value={nome} onblur={renomear} title="Clique para mudar o nome"
         onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
  {#if marcador}<span class="sub">{numero(marcador.quantidade)} {marcador.quantidade === 1 ? "item" : "itens"}</span>{/if}
  <span class="espaco"></span>
  <button class="btn perigo" onclick={apagarMarcador}><Icone nome="lixeira" tamanho={20} />Apagar marcador</button>
</div>
{#key id}
  <Grade fonte={"marcador:" + id} topo={64} ativa={!app.escolhendo} vazioTitulo="Nenhuma foto com este marcador"
         vazioTexto="Selecione fotos em qualquer tela e toque em <b>Adicionar marcador</b>." />
{/key}
