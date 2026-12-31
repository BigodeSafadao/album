<script>
  // Música de um momento, álbum, período ou retrospectiva: aleatória (padrão), sem música ou uma das suas.
  // Vale para a apresentação de slides e para o vídeo exportado.
  import { onDestroy, onMount } from "svelte";
  import { api, put } from "../lib/api.js";
  import { app, avisar } from "../lib/estado.svelte.js";
  import Icone from "./Icone.svelte";

  const d = app.escolherMusica;     // { chave, titulo }
  let musicas = $state([]), escolhida = $state(undefined), tocando = $state(null), carregou = $state(false);
  let previa = null;
  onMount(async () => {
    try {
      const r = await api(`/api/musicas?chave=${encodeURIComponent(d.chave)}`);
      musicas = r.musicas; escolhida = r.escolhida; carregou = true;
    } catch (e) { avisar(e.message); }
  });
  onDestroy(parar);
  const nomeBonito = (n) => n.replace(/\.[^.]+$/, "");

  function parar() {
    if (previa) { previa.pause(); previa.removeAttribute("src"); previa.load(); previa = null; }
    tocando = null;
  }
  function ouvir(nome) {
    if (tocando === nome) { parar(); return; }
    parar();
    previa = new Audio(`/api/musicas/${encodeURIComponent(nome)}`);
    previa.volume = 0.4;
    previa.addEventListener("loadedmetadata", () => { if (previa && previa.duration > 60) previa.currentTime = previa.duration * 0.3; }, { once: true });
    previa.play().catch(() => {});
    tocando = nome;
    const esta = previa;
    setTimeout(() => { if (previa === esta) parar(); }, 20000);    // um trecho de 20 s
  }
  async function escolher(valor) {
    try {
      const r = await put("/api/musicas/escolha", { chave: d.chave, musica: valor });
      escolhida = r.escolhida;
      avisar(valor === null ? "Música aleatória" : valor === "" ? "Sem música neste momento" : `Música: ${nomeBonito(valor)}`);
      parar();
      app.escolherMusica = null;
    } catch (e) { avisar(e.message); }
  }
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.escolherMusica = null; }}>
  <div class="modal" style="width:min(480px,92vw)" role="dialog" aria-modal="true">
    <div class="m-cab"><h3>Música</h3><div class="caminho">{d.titulo ? d.titulo + " · " : ""}vale para os slides e para o vídeo</div></div>
    <div class="lista-musicas">
      <button class="opcao-musica" class:marcada={carregou && escolhida === null} onclick={() => escolher(null)}>
        <Icone nome="aleatorio" tamanho={20} /><span><b>Aleatória</b><small>Uma das suas, diferente a cada vez</small></span>
      </button>
      <button class="opcao-musica" class:marcada={escolhida === ""} onclick={() => escolher("")}>
        <Icone nome="semMusica" tamanho={20} /><span><b>Sem música</b><small>Só o som dos vídeos</small></span>
      </button>
      {#each musicas as nome (nome)}
        <div class="opcao-musica" class:marcada={escolhida === nome}>
          <button class="icone" title={tocando === nome ? "Parar" : "Ouvir um trecho"} onclick={() => ouvir(nome)}>
            <Icone nome={tocando === nome ? "pausa" : "play"} tamanho={20} /></button>
          <button class="nome-musica" onclick={() => escolher(nome)}><b>{nomeBonito(nome)}</b>
            {#if escolhida === nome}<small>Escolhida: toca primeiro, desde o começo</small>{/if}</button>
        </div>
      {:else}
        {#if carregou}<p class="meta" style="padding:8px 14px">Nenhuma música sua na pasta. Coloque MP3 em Ferramentas → Música das apresentações.</p>{/if}
      {/each}
    </div>
    <div class="m-rodape">
      {#if musicas.length}<button class="btn sec" style="margin-right:auto" onclick={() => { parar(); app.escolherMusica = null; app.nomesMusicas = true; }}>
        <Icone nome="editar" tamanho={18} />Dar nome às músicas</button>{/if}
      <button class="btn sec" onclick={() => (app.escolherMusica = null)}>Fechar</button></div>
  </div>
</div>
