<script>
  import Icone from "./Icone.svelte";
  import { app } from "../lib/estado.svelte.js";
  import { comSelecao } from "../lib/selecao.js";
  import { numero } from "../lib/util.js";

  let tela = $derived(app.rota.tela);
  let lixo = $derived(tela === "trancada" && !!app.trancada && app.trancada.vista === "lixeira");      // a lixeira de dentro dela
  let n = $derived(app.selecionados);
  let favorita = $derived.by(() => { n; return app.grade ? app.grade.selecaoFavorita() : false; });
</script>

<header class="topo selecao">
  <button class="icone" title="Cancelar seleção (Esc)" onclick={() => app.grade && app.grade.limparSelecao()}><Icone nome="fechar" /></button>
  <span class="contagem">{n === 1 ? "1 selecionado" : `${numero(n)} selecionados`}</span>
  <div class="espaco"></div>
  {#if tela === "trancada" && !lixo}
    <button class="btn {app.trancada && app.trancada.vista === "conferir" ? "" : "sec"} com-icone" title="A IA errou: volta para Fotos, e ela aprende com as parecidas" onclick={() => comSelecao("intima-nao")}><Icone nome="fechar" tamanho={20} />Não é íntimo</button>
    {#if app.trancada && app.trancada.vista === "conferir"}<button class="btn sec com-icone" title="A IA acertou: sai desta lista e continua guardado" onclick={() => comSelecao("intima-sim")}><Icone nome="check" tamanho={20} />Está certo</button>{/if}
    <button class="btn sec com-icone" title="Pôr numa pasta sua, aqui dentro" onclick={() => comSelecao("pasta-trancada")}><Icone nome="albumMais" tamanho={20} />Pôr numa pasta</button>
    {#if app.trancada && app.trancada.vista === "minha"}<button class="btn sec com-icone" title="Sai desta pasta e a IA não põe de novo" onclick={() => comSelecao("nao-e-daqui")}><Icone nome="removerDoAlbum" tamanho={20} />Não é daqui</button>{/if}
    <button class="icone" title="Tirar da pasta trancada, sem ensinar a IA" onclick={() => comSelecao("destrancar")}><Icone nome="cadeadoAberto" /></button>
    <button class="btn perigo com-icone" title="Mandar para a lixeira da Pasta trancada (Delete)" onclick={() => comSelecao("lixeira")}><Icone nome="lixeira" tamanho={20} />Apagar</button>
    <span class="divisor"></span>
  {:else if tela === "lixeira" || lixo}
    <button class="btn sec com-icone" onclick={() => comSelecao("restaurar")}><Icone nome="restaurar" tamanho={20} />Restaurar</button>
    <button class="btn perigo com-icone" onclick={() => comSelecao("excluir")}><Icone nome="excluirSempre" tamanho={20} />Excluir para sempre</button>
    <span class="divisor"></span>
  {:else}
    <button class="icone" class:favorito={favorita} title={favorita ? "Tirar dos favoritos (F)" : "Favoritar (F)"} onclick={() => comSelecao("favoritar")}>
      <Icone nome={favorita ? "estrelaCheia" : "estrela"} />
    </button>
    <button class="icone" title="Adicionar a um álbum" onclick={() => comSelecao("album")}><Icone nome="albumMais" /></button>
    <button class="icone" title="Adicionar marcador" onclick={() => comSelecao("marcador")}><Icone nome="marcador" /></button>
    {#if tela === "item"}
      <button class="btn sec com-icone" title="É este item: vira exemplo" onclick={() => comSelecao("item-sim")}><Icone nome="check" tamanho={20} />É</button>
      <button class="btn sec com-icone" title="Não é este item: sai daqui e ensina o app" onclick={() => comSelecao("item-nao")}><Icone nome="fechar" tamanho={20} />Não é</button>
      <button class="icone" title="Não sei: guardar em “Em dúvida” para olhar com calma" onclick={() => comSelecao("item-talvez")}><Icone nome="ajuda" /></button>
    {:else}
      <button class="icone" title="Ensinar item (ex.: Minha moto): o app procura as outras fotos dele" onclick={() => comSelecao("item")}><Icone nome="ia" /></button>
    {/if}
    {#if tela === "pessoa"}
      <button class="btn sec com-icone" title="Não é esta pessoa: sai daqui e ensina a IA" onclick={() => comSelecao("pessoa-nao")}><Icone nome="fechar" tamanho={20} />Não é</button>
      <button class="btn sec com-icone" title="É outra pessoa: escolher quem" onclick={() => comSelecao("pessoa-outra")}><Icone nome="pessoa" tamanho={20} />É outra</button>
    {:else}
      <button class="icone" title="Quem é? Dizer quem está nestas fotos" onclick={() => comSelecao("pessoa")}><Icone nome="pessoa" /></button>
    {/if}
    <button class="icone" title="Corrigir a data" onclick={() => comSelecao("data")}><Icone nome="calendario" /></button>
    <button class="icone" title="Dizer onde foi (lugar)" onclick={() => comSelecao("lugar")}><Icone nome="mapa" /></button>
    <button class="icone" title="Fazer uma colagem (2 a 20 fotos)" disabled={n < 2 || n > 20} onclick={() => comSelecao("colagem")}><Icone nome="colagem" /></button>
    <button class="icone" title="Apresentação de slides com as selecionadas" onclick={() => comSelecao("slides")}><Icone nome="slides" /></button>
    <button class="icone" title="Criar vídeo (MP4 com música) com as selecionadas" onclick={() => comSelecao("video")}><Icone nome="filme" /></button>
    {#if tela === "marcador"}
      <button class="icone" title="Tirar deste marcador (a foto continua no app)" onclick={() => comSelecao("remover-marcador")}><Icone nome="removerDoAlbum" /></button>
    {/if}
    {#if tela === "album"}
      <button class="icone" title="Remover do álbum (a foto continua no app)" onclick={() => comSelecao("remover-do-album")}><Icone nome="removerDoAlbum" /></button>
      <button class="icone" title="Usar como capa do álbum" disabled={n !== 1} onclick={() => comSelecao("capa")}><Icone nome="capa" /></button>
    {/if}
    <button class="icone" title={tela === "arquivo" ? "Desarquivar: voltar para Fotos (Shift+A)" : "Arquivar (Shift+A)"} onclick={() => comSelecao("arquivar")}>
      <Icone nome={tela === "arquivo" ? "desarquivar" : "arquivar"} />
    </button>
    <button class="icone" title="Mover para a pasta trancada" onclick={() => comSelecao("trancar")}><Icone nome="cadeado" /></button>
    <button class="icone perigoso" title="Mandar para a lixeira (Delete)" onclick={() => comSelecao("lixeira")}><Icone nome="lixeira" /></button>
    <span class="divisor"></span>
  {/if}
  <button class="icone" title="Mostrar na pasta" disabled={n !== 1} onclick={() => comSelecao("pasta")}><Icone nome="pasta" /></button>
  <button class="icone" title="Baixar (Shift+D)" onclick={() => comSelecao("baixar")}><Icone nome="baixar" /></button>
</header>
