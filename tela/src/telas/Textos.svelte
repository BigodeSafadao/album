<script>
  // Etapa 7.3: fotos com bastante texto escrito (prints, documentos, boletos, cardápios), que a IA leu.
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { app } from "../lib/estado.svelte.js";
</script>

<div class="cab-pagina">
  <button class="icone" title="Voltar" onclick={() => history.back()}><Icone nome="voltar" /></button>
  <h1>Prints e documentos</h1>
  <span class="sub">fotos com texto escrito · busque uma palavra lá em cima para achar</span>
</div>
<Grade fonte="com_texto" topo={64} ativa={!app.escolhendo} vazioTitulo="Nenhuma foto com texto ainda"
       vazioTexto="A IA lê o texto das fotos em segundo plano (Ferramentas → Inteligência artificial → <b>Ler o texto dentro das fotos</b>)." />
