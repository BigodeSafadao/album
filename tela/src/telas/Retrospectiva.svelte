<script>
  // Retrospectiva: o resumo de um ano, escolhido pelo app (favoritas, um pouco de cada momento e de cada mês).
  import Icone from "../componentes/Icone.svelte";
  import { api, miniatura } from "../lib/api.js";
  import { app, apresentar, avisar, criarVideo, escolherMusica, ir } from "../lib/estado.svelte.js";
  import { criarLista } from "../lib/lista.js";
  import { numero } from "../lib/util.js";

  let { ano } = $props();
  let r = $state(null);
  $effect(() => { ano; api(`/api/retrospectiva/${ano}`).then((x) => (r = x)).catch((e) => { avisar(e.message); ir("momentos"); }); });
  const assistir = () => apresentar({ ids: r.itens.map((x) => [x[0], x[4], x[2], x[3], x[5]]), titulo: `Seu ${ano}`, subtitulo: `${numero(r.total)} fotos e vídeos · ${r.momentos} momentos`, chave: `retrospectiva:${ano}` });
  function abrir(i) {
    app.visor = { grade: Object.assign(criarLista(r.itens), { sequencia: false }), chave: "lista", i };
  }
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div style="display:flex;align-items:center;gap:8px">
    <button class="icone" title="Voltar para Momentos" onclick={() => ir("momentos")}><Icone nome="voltar" /></button>
    <h1 style="margin:0">Seu {ano}</h1>
    <span class="espaco" style="flex:1"></span>
    {#if r && r.ids.length}<button class="btn" onclick={assistir}><Icone nome="slides" tamanho={20} />Assistir retrospectiva</button>
      <button class="btn sec" onclick={() => criarVideo({ fonte: `retrospectiva:${ano}`, titulo: `Seu ${ano}`, subtitulo: `${numero(r.total)} fotos e vídeos · ${r.momentos} momentos` })}><Icone nome="filme" tamanho={20} />Criar vídeo</button>
      <button class="icone" onclick={() => escolherMusica({ chave: `retrospectiva:${ano}`, titulo: `Seu ${ano}` })} title="Música da retrospectiva"><Icone nome="musica" /></button>{/if}
  </div>
  {#if r && !r.total}
    <div class="vazio-linha"><h2>Nenhuma foto de câmera ou celular em {ano}</h2>
      <p>A retrospectiva usa as fotos com data confiável (prints e imagens baixadas não contam).</p></div>
  {:else if r}
    <div class="numeros-retro">
      <div><b>{numero(r.total)}</b><span>fotos e vídeos</span></div>
      <div><b>{numero(r.dias_com_fotos)}</b><span>dias com fotos</span></div>
      <div><b>{numero(r.momentos)}</b><span>momentos</span></div>
      <div><b>{numero(r.favoritas)}</b><span>favoritas</span></div>
      {#if r.mes_mais}<div><b>{r.mes_mais.mes}</b><span>mês com mais fotos ({numero(r.mes_mais.fotos)})</span></div>{/if}
      {#if r.dia_mais}<div><b>{r.dia_mais.nome.replace(" de " + ano, "")}</b><span>dia com mais fotos ({numero(r.dia_mais.fotos)})</span></div>{/if}
    </div>
    {#if r.maiores_momentos && r.maiores_momentos.length}
      <div class="chips-proximas" style="margin-bottom:18px">
        {#each r.maiores_momentos as m (m.id)}<a class="chip-proxima" href="#/momento/{m.id}"><b>{m.titulo}</b><span>{numero(m.quantidade)} fotos</span></a>{/each}
      </div>
    {/if}
    <h2 class="titulo-secao" style="margin-top:8px">As escolhidas ({r.ids.length})</h2>
    <div class="grade-retro">
      {#each r.ids as id, i (id)}
        <button class="foto-retro" style="background-image:url({miniatura(id)})" onclick={() => abrir(i)} aria-label="Abrir foto"></button>
      {/each}
    </div>
  {/if}
</div>
