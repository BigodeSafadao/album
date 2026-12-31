<script>
  import Grade from "../componentes/Grade.svelte";
  import { app } from "../lib/estado.svelte.js";
</script>

<div class="cab-pagina"><h1>Arquivo</h1>
  <span class="sub">Fotos arquivadas saem da tela Fotos, mas continuam nos álbuns e nos favoritos.</span></div>
<Grade fonte="arquivo" topo={64} ativa={!app.escolhendo} vazioTitulo="Nada arquivado"
       vazioTexto="Arquive prints, documentos e fotos que você quer guardar, mas não ver o tempo todo. Selecione e use 🗄 (ou <b>Shift + A</b>)." />
