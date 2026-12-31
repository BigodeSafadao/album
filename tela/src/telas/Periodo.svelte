<script>
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, apagar, patch } from "../lib/api.js";
  import { app, apresentar, avisar, criarVideo, escolherMusica, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let { id } = $props();
  let p = $state(null);
  let editar = $state(null);
  async function carregar() {
    try { p = (await api("/api/periodos")).find((x) => x.id === +id); if (!p) ir("momentos"); } catch (e) { avisar(e.message); }
  }
  $effect(() => { id; app.versaoDados; carregar(); });
  const br = (x) => x ? x.split("-").reverse().join("/") : "hoje";
  async function salvar() {
    try { await patch(`/api/periodos/${id}`, { nome: editar.nome, inicio: editar.inicio, fim: editar.fim || null }); editar = null; carregar(); app.versaoDados++; }
    catch (e) { avisar(e.message); }
  }
  function apagarPeriodo() {
    app.dialogo = { tipo: "confirmar", titulo: `Apagar o período "${p.nome}"?`, botao: "Apagar", perigo: true,
      texto: "Só o período é apagado. As fotos continuam no app e no HD.",
      aoConfirmar: async () => { await apagar(`/api/periodos/${id}`); ir("momentos"); } };
  }
</script>

<div class="cab-pagina">
  <button class="icone" title="Voltar para Momentos" onclick={() => ir("momentos")}><Icone nome="voltar" /></button>
  <Icone nome="periodo" />
  {#if p}
    <h1>{p.nome}</h1>
    <span class="sub">{br(p.inicio)} a {br(p.fim)} · {numero(p.quantidade)} itens</span>
    <span class="espaco"></span>
    <button class="btn" onclick={() => apresentar({ fonte: "periodo:" + id, titulo: p.nome, subtitulo: `${br(p.inicio)} a ${br(p.fim)}` })}><Icone nome="slides" tamanho={20} />Assistir</button>
    <button class="btn sec" title="Criar vídeo (MP4 com música)" onclick={() => criarVideo({ fonte: "periodo:" + id, titulo: p.nome, subtitulo: `${br(p.inicio)} a ${br(p.fim)}` })}><Icone nome="filme" tamanho={20} />Criar vídeo</button>
    <button class="icone" onclick={() => escolherMusica({ chave: "periodo:" + id, titulo: p.nome })} title="Música deste período"><Icone nome="musica" /></button>
    <button class="btn sec" title="Editar o período" onclick={() => (editar = { nome: p.nome, inicio: p.inicio, fim: p.fim || "" })}><Icone nome="editar" tamanho={18} />Editar</button>
    <button class="btn perigo" onclick={apagarPeriodo}><Icone nome="lixeira" tamanho={18} />Apagar</button>
  {/if}
</div>
{#key id}
  <Grade fonte={"periodo:" + id} topo={64} ativa={!app.escolhendo} vazioTitulo="Nenhuma foto neste período" vazioTexto="" />
{/key}
{#if editar}
  <div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) editar = null; }}>
    <div class="modal" style="width:min(480px,94vw)" role="dialog" aria-modal="true">
      <div class="m-cab"><h3>Editar período</h3></div>
      <form class="corpo-opcoes" onsubmit={(e) => { e.preventDefault(); salvar(); }}>
        <label class="rotulo">Nome<input class="campo" bind:value={editar.nome} /></label>
        <div class="linha-campos">
          <label>Começo<input class="campo" type="date" bind:value={editar.inicio} /></label>
          <label>Fim (vazio = até hoje)<input class="campo" type="date" bind:value={editar.fim} /></label>
        </div>
        <div class="m-rodape" style="padding:16px 0 0"><button type="button" class="btn sec" onclick={() => (editar = null)}>Cancelar</button><button class="btn" type="submit">Salvar</button></div>
      </form>
    </div>
  </div>
{/if}
