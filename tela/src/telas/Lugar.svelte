<script>
  // As fotos de uma cidade ("lugar:...") ou de um pedaço do mapa ("area:...").
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api } from "../lib/api.js";
  import { app, apresentar, criarVideo } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";
  let { fonte } = $props();
  const cidade = fonte.startsWith("lugar:") ? fonte.slice(6).split("|") : null;
  const titulo = cidade ? cidade[0] || cidade[2] || "Lugar sem nome" : "Neste ponto do mapa";
  let total = $state(null);
  $effect(() => { app.versaoDados; api(`/api/linha/meses?fonte=${encodeURIComponent(fonte)}`).then((r) => (total = r.total)).catch(() => {}); });
</script>

<div class="cab-pagina">
  <button class="icone" title="Voltar" onclick={() => history.back()}><Icone nome="voltar" /></button>
  <h1>{titulo}</h1>
  <span class="sub">{cidade ? cidade.slice(1).filter(Boolean).join(", ") + " · " : ""}{total == null ? "" : `${numero(total)} ${total === 1 ? "item" : "itens"}`}</span>
  <span class="espaco"></span>
  {#if total}
    <button class="btn" onclick={() => apresentar({ fonte, titulo: cidade ? titulo : "", chave: fonte })}><Icone nome="slides" tamanho={20} />Assistir</button>
    <button class="btn sec" onclick={() => criarVideo({ fonte, chave: fonte, titulo: cidade ? titulo : "" })}><Icone nome="filme" tamanho={20} />Criar vídeo</button>
  {/if}
</div>
<Grade {fonte} topo={64} ativa={!app.escolhendo} vazioTitulo="Nenhuma foto aqui" vazioTexto="" />
