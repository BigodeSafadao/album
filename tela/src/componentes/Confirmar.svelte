<script>
  import { onDestroy } from "svelte";
  import { app, avisar } from "../lib/estado.svelte.js";
  let ocupado = $state(false), confirmado = false;
  const d = app.dialogo;
  // Fechou sem confirmar (Cancelar, Esc ou clique fora): quem abriu pode desfazer o que estava esperando.
  onDestroy(() => { if (!confirmado && d.aoCancelar) d.aoCancelar(); });
  async function confirmar() {
    ocupado = true;
    try { await d.aoConfirmar(); confirmado = true; app.dialogo = null; }
    catch (e) { avisar(e.message, { ms: 6000 }); ocupado = false; }
  }
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.dialogo = null; }}>
  <div class="modal" style="width:min(520px,92vw)" role="dialog" aria-modal="true">
    <div class="m-cab"><h3>{d.titulo}</h3></div>
    <div class="m-corpo">{d.texto}</div>
    <div class="m-rodape">
      <button class="btn sec" onclick={() => (app.dialogo = null)}>Cancelar</button>
      <button class="btn" class:perigo-cheio={d.perigo} disabled={ocupado} onclick={confirmar}>{d.botao || "Confirmar"}</button>
    </div>
  </div>
</div>
