<script>
  // Uma linha do tempo (Fotos, Favoritos, Arquivo, Lixeira, um álbum ou o "escolher fotos").
  import { onMount, onDestroy } from "svelte";
  import { criarLinha } from "../lib/linha.js";
  import { app } from "../lib/estado.svelte.js";

  let { fonte = "fotos", ordem = "", tituloGrupo = "", rotuloGrupo = "", ativa = true, modoEscolha = false, topo = 0, vazioTitulo = "Nada por aqui",
        vazioTexto = "", aoSelecao = null } = $props();

  let rolagem, conteudo, barra, balao;
  let vazia = $state(false);
  let rolou = $state(false);      // rolou para baixo: o topo ganha relevo (as fotos passam por baixo)
  let grade = $state(null);

  onMount(() => {
    const g = criarLinha({
      rolagem, conteudo, barra, balao, fonte, ordem, tituloGrupo, rotuloGrupo, modoEscolha,
      aoAbrir: (chave, i) => { app.visor = { grade: g, chave, i }; },
      aoMudarSelecao: (n) => { if (app.grade === g) app.selecionados = n; aoSelecao && aoSelecao(n); },
      aoMudarZoom: (nivel, max) => { app.zoom = { nivel, max }; },
      aoVazio: (v) => { vazia = v; },
    });
    grade = g;
    g.iniciar().catch((e) => console.warn(e));
  });

  onDestroy(() => {
    if (!grade) return;
    grade.destruir();
    if (app.grade === grade) { app.grade = null; app.selecionados = 0; }
  });

  // A grade da tela que está aberta é a que recebe os atalhos e a barra de seleção.
  $effect(() => {
    if (!grade) return;
    if (ativa) {
      app.grade = grade;
      app.selecionados = grade.ids().length;
      queueMicrotask(() => { grade.voltarLugar(); grade.medir(); grade.focar(); });
    } else if (app.grade === grade) {
      app.grade = null;
    }
  });

  // Algo mudou (favoritou, arquivou...) ou chegaram fotos novas: pede de novo, sem perder o lugar.
  let versaoVista = app.versaoDados, novidadeVista = app.novidades;
  $effect(() => {
    const v = app.versaoDados;
    if (grade && v !== versaoVista) { versaoVista = v; grade.recarregar(); }
  });
  $effect(() => {
    const n = app.novidades;
    if (grade && n !== novidadeVista) { novidadeVista = n; grade.atualizar(); }
  });
</script>

<div class="area-grade" class:rolou style="top:{topo}px">
  <div class="rolagem" bind:this={rolagem} tabindex="-1" onscroll={() => { const r = rolagem.scrollTop > 4; if (r !== rolou) rolou = r; }}>
    <div class="conteudo" bind:this={conteudo}></div>
    {#if vazia}
      <div class="vazio-linha"><h2>{vazioTitulo}</h2><p>{@html vazioTexto}</p></div>
    {/if}
  </div>
  <div class="barra-datas" bind:this={barra} title="Arraste para ir a outra data"><div class="mira"></div><div class="posicao"></div></div>
  <div class="balao-data" bind:this={balao}></div>
</div>
