<script>
  import Icone from "../componentes/Icone.svelte";
  import { api, miniatura } from "../lib/api.js";
  import { app, avisar, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let marcadores = $state(null);
  $effect(() => { app.versaoDados; api("/api/marcadores").then((m) => (marcadores = m)).catch((e) => avisar(e.message)); });
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div class="linha-topo" style="margin-bottom:22px">
    <div><div style="display:flex;align-items:center;gap:8px"><button class="icone" title="Voltar para Álbuns" onclick={() => ir("albuns")}><Icone nome="voltar" /></button><h1 style="margin:0">Marcadores</h1></div>
      <p class="sub" style="margin:0">Etiquetas suas para achar as fotos depois (ex.: Praia, Família, Documentos). Uma foto pode ter vários.</p></div>
  </div>
  {#if marcadores && !marcadores.length}
    <div class="vazio-linha" style="margin-top:8vh"><h2>Nenhum marcador ainda</h2>
      <p>Selecione fotos e toque em <b>Adicionar marcador</b> na barra de cima, ou escreva no painel de informações (tecla <b>I</b>) de uma foto aberta.</p></div>
  {/if}
  <div class="grade-albuns">
    {#each marcadores || [] as m (m.id)}
      <a class="album-cartao" href="#/marcador/{m.id}">
        <div class="capa" style={m.capa_id ? `background-image:url(${miniatura(m.capa_id)})` : ""}>{#if !m.capa_id}<Icone nome="marcador" tamanho={48} />{/if}</div>
        <div class="nome">{m.nome}</div>
        <div class="meta">{numero(m.quantidade)} {m.quantidade === 1 ? "item" : "itens"}</div>
      </a>
    {/each}
  </div>
</div>
