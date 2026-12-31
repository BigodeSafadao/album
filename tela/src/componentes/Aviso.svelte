<script>
  import { app } from "../lib/estado.svelte.js";
  async function clicar() {
    const a = app.aviso; app.aviso = null;
    if (a && a.acao) await a.acao();
  }
</script>

<div class="aviso-rapido" class:ver={!!app.aviso}>
  <span>{app.aviso ? app.aviso.texto : ""}</span>
  {#if app.aviso && app.aviso.acao}<button onclick={clicar}>{app.aviso.rotulo}</button>{/if}
</div>
