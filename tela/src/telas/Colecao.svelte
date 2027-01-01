<script>
  // Uma coleção que a IA montou sozinha (Motos, Praia, Aniversários...).
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api } from "../lib/api.js";
  import { app, apresentar, criarVideo, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";
  let { nome } = $props();
  let c = $state(null), sumiu = $state(false);
  $effect(() => { nome; api("/api/colecoes").then((r) => { c = r.colecoes.find((x) => x.nome === nome) || null; sumiu = !c; }).catch(() => (sumiu = true)); });
  const fonte = $derived(c ? "colecao:" + c.frase : "");
</script>

<div class="cab-pagina">
  <button class="icone" title="Voltar para Explorar" onclick={() => ir("explorar")}><Icone nome="voltar" /></button>
  <h1>{nome}</h1>
  {#if c}<span class="sub">{numero(c.fotos)} fotos · montada pela IA</span>
    <span class="espaco"></span>
    <button class="btn" onclick={() => apresentar({ fonte, titulo: nome, chave: fonte })}><Icone nome="slides" tamanho={20} />Assistir</button>
    <button class="btn sec" onclick={() => criarVideo({ fonte, chave: fonte, titulo: nome })}><Icone nome="filme" tamanho={20} />Criar vídeo</button>{/if}
</div>
{#if c}
  {#key fonte}
    <Grade {fonte} ordem="relevancia" topo={64} ativa={!app.escolhendo} tituloGrupo="As mais certas primeiro"
           rotuloGrupo="Quer mais precisão? Selecione algumas e use “Ensinar item”" vazioTitulo="Nenhuma foto" vazioTexto="" />
  {/key}
{:else if sumiu}<div class="vazio-linha"><h2>Esta coleção não existe mais</h2></div>{/if}
