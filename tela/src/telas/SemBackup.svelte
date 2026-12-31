<script>
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api } from "../lib/api.js";
  import { app, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";
  let { id } = $props();
  let hd = $state(null);
  $effect(() => { id; api("/api/backup/mapa").then((m) => (hd = m.hds.find((h) => h.id === +id) || null)).catch(() => {}); });
</script>

<div class="cab-pagina">
  <button class="icone" title="Voltar para o Mapa de backup" onclick={() => ir("backup")}><Icone nome="voltar" /></button>
  <h1>Só em {hd ? hd.nome : "um HD"}</h1>
  {#if hd}<span class="sub">{numero(hd.so_aqui)} sem cópia em outro HD</span>{/if}
</div>
{#key id}
  <Grade fonte={"sem_backup:" + id} topo={64} ativa={!app.escolhendo} vazioTitulo="Tudo com backup"
         vazioTexto="Todas as fotos deste HD também existem em outro HD." />
{/key}
