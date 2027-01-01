<script>
  import Icone from "../componentes/Icone.svelte";
  import Grade from "../componentes/Grade.svelte";
  import { app, ir } from "../lib/estado.svelte.js";
</script>

<div class="cab-pagina"><button class="icone" title="Voltar para Álbuns" onclick={() => ir("albuns")}><Icone nome="voltar" /></button><h1>Favoritos</h1></div>
<Grade fonte="favoritos" topo={64} ativa={!app.escolhendo} vazioTitulo="Nenhum favorito ainda"
       vazioTexto="Abra uma foto e toque na ☆ (ou aperte <b>F</b>). Também dá para selecionar várias e favoritar de uma vez." />
