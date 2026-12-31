<script>
  // Dar nome às músicas: renomeia o arquivo na pasta de músicas do app (a extensão continua a mesma).
  import { onDestroy, onMount } from "svelte";
  import { api, patch } from "../lib/api.js";
  import { app, avisar } from "../lib/estado.svelte.js";
  import Icone from "./Icone.svelte";

  let musicas = $state([]), carregou = $state(false), editando = $state(null), texto = $state("");
  let tocando = $state(null), previa = null;
  const nomeBonito = (n) => n.replace(/\.[^.]+$/, "");
  async function carregar() {
    try { musicas = (await api("/api/musicas")).musicas; carregou = true; } catch (e) { avisar(e.message); }
  }
  onMount(carregar);
  onDestroy(parar);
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
    setTimeout(() => { if (previa === esta) parar(); }, 20000);
  }
  function editar(nome) { editando = nome; texto = nomeBonito(nome); }
  async function salvar(nome) {
    const novo = texto.trim();
    if (!novo || novo === nomeBonito(nome)) { editando = null; return; }
    try {
      if (tocando === nome) parar();
      const r = await patch(`/api/musicas/${encodeURIComponent(nome)}`, { novo });
      musicas = musicas.map((m) => (m === nome ? r.nome : m)).sort((a, b) => a.localeCompare(b, "pt-BR"));
      editando = null;
      avisar(`Agora se chama “${nomeBonito(r.nome)}”`);
    } catch (e) { avisar(e.message); }
  }
  const focar = (el) => { el.focus(); el.select(); };
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.nomesMusicas = false; }}>
  <div class="modal" style="width:min(520px,92vw)" role="dialog" aria-modal="true">
    <div class="m-cab"><h3>Dar nome às músicas</h3>
      <div class="caminho">Ouça um trecho e escreva o nome. Os momentos que já usavam a música continuam com ela.</div></div>
    <div class="lista-musicas">
      {#each musicas as nome (nome)}
        <div class="opcao-musica">
          <button class="icone" title={tocando === nome ? "Parar" : "Ouvir um trecho"} onclick={() => ouvir(nome)}>
            <Icone nome={tocando === nome ? "pausa" : "play"} tamanho={20} /></button>
          {#if editando === nome}
            <input class="campo nome-editando" bind:value={texto} maxlength="100" use:focar
                   onkeydown={(e) => { if (e.key === "Enter") salvar(nome); else if (e.key === "Escape") { e.stopPropagation(); editando = null; } }} />
            <button class="btn" onclick={() => salvar(nome)}>Salvar</button>
          {:else}
            <button class="nome-musica" title="Mudar o nome" onclick={() => editar(nome)}><b>{nomeBonito(nome)}</b></button>
            <button class="icone" title="Mudar o nome" onclick={() => editar(nome)}><Icone nome="editar" tamanho={18} /></button>
          {/if}
        </div>
      {:else}
        {#if carregou}<p class="meta" style="padding:8px 14px">Nenhuma música sua na pasta de músicas.</p>{/if}
      {/each}
    </div>
    <div class="m-rodape"><button class="btn sec" onclick={() => (app.nomesMusicas = false)}>Fechar</button></div>
  </div>
</div>
