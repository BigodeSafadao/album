<script>
  // Um item que você ensinou ("Minha moto"): suas fotos confirmadas primeiro, depois as que o app achou.
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import Revisar from "../componentes/Revisar.svelte";
  import { api, patch } from "../lib/api.js";
  import { app, apresentar, avisar, criarVideo, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let { id } = $props();
  let it = $state(null), nome = $state(""), revisando = $state(false), calma = $state(false);
  async function carregar() {
    try { it = await api(`/api/itens/${id}`); nome = it.nome; }
    catch (e) { avisar(e.message); ir("explorar"); }
  }
  $effect(() => { id; app.versaoDados; carregar(); });
  async function salvar() {
    if (!it || nome.trim() === it.nome) return;
    try { it = await patch(`/api/itens/${id}`, { nome }); dadosMudaram(); } catch (e) { avisar(e.message); }
    nome = it.nome;
  }
  function apagar() {
    app.dialogo = { tipo: "confirmar", titulo: `Apagar o item ${it.nome}?`, botao: "Apagar item",
      texto: "O app esquece o que aprendeu sobre este item. Nenhuma foto é apagada.",
      aoConfirmar: async () => { await api(`/api/itens/${id}`, { method: "DELETE" }); dadosMudaram(); ir("explorar"); } };
  }
  const recado = $derived(!it ? "" : it.exemplos_lidos < it.exemplos && it.exemplos_lidos < it.minimo
    ? "A IA ainda não leu estas fotos. O item começa a procurar sozinho assim que ela ler."
    : it.confirmadas < it.minimo ? `Confirme pelo menos ${it.minimo} fotos para o app começar a achar as outras sozinho.` : "");
</script>

<div class="cab-pagina">
  <button class="icone" title="Voltar para Explorar" onclick={() => ir("explorar")}><Icone nome="voltar" /></button>
  {#if it}
    <input class="titulo-editavel" bind:value={nome} maxlength="60" title="Clique para mudar o nome" onblur={salvar}
           onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") { nome = it.nome; e.currentTarget.blur(); } }} />
    <span class="sub" title={recado}>{recado || `${numero(it.confirmadas)} suas · ${numero(it.automaticas)} do app`}</span>
    <span class="espaco"></span>
    {#if it.duvidas}<button class="btn" onclick={() => { calma = false; revisando = true; }}><Icone nome="ajuda" tamanho={20} />Revisar {numero(it.duvidas)}</button>{/if}
    {#if it.talvez}<button class="btn sec" title="As que você marcou com “?”" onclick={() => { calma = true; revisando = true; }}>Em dúvida {numero(it.talvez)}</button>{/if}
    <button class="icone" title="Assistir" onclick={() => apresentar({ fonte: "item:" + id, titulo: it.nome, chave: "item:" + id })}><Icone nome="slides" /></button>
    <button class="icone" title="Criar vídeo" onclick={() => criarVideo({ fonte: "item:" + id, chave: "item:" + id, titulo: it.nome })}><Icone nome="filme" /></button>
    <button class="icone" title="Apagar o item (as fotos ficam)" onclick={apagar}><Icone nome="excluirSempre" /></button>
  {/if}
</div>
{#key id}
  <Grade fonte={"item:" + id} ordem="relevancia" topo={64} ativa={!app.escolhendo && !revisando}
         tituloGrupo="Confirmadas primeiro, depois as que o app achou" rotuloGrupo="Apareceu uma errada? Selecione e clique em “Não é”"
         vazioTitulo="Nenhuma foto ainda" vazioTexto="Selecione fotos do item em Fotos e use “Ensinar item”." />
{/key}
{#if revisando}<Revisar {calma} base={"/api/itens/" + id} pergunta={`É ${it.nome}?`} aoFechar={() => (revisando = false)} />{/if}
