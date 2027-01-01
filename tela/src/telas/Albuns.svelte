<script>
  import { api, post, miniatura } from "../lib/api.js";
  import { app, avisar, ir } from "../lib/estado.svelte.js";
  import { duracao, numero, periodo } from "../lib/util.js";
  import Icone from "../componentes/Icone.svelte";

  let albuns = $state(null);
  async function carregar() { try { albuns = await api("/api/albuns"); } catch (e) { avisar(e.message); } }
  $effect(() => { app.versaoDados; carregar(); });
  let meus = $derived((albuns || []).filter((a) => !a.serie));
  let series = $derived((albuns || []).filter((a) => a.serie));

  async function criar() {
    const nome = prompt("Nome do novo álbum:", "");
    if (nome === null) return;
    const a = await post("/api/albuns", { nome });
    ir("album/" + a.id);
  }
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div class="linha-topo" style="margin-bottom:22px">
    <h1>Álbuns</h1>
    <button class="btn" onclick={criar}>+ Criar álbum</button>
  </div>
  <div class="atalhos-albuns">
    <a href="#/favoritos"><Icone nome="estrela" tamanho={22} />Favoritos</a>
    <a href="#/pastas"><Icone nome="pasta" tamanho={22} />Pastas do HD</a>
    <a href="#/marcadores"><Icone nome="marcador" tamanho={22} />Marcadores</a>
  </div>
  {#if albuns && !meus.length}
    <p class="sub">Nenhum álbum seu ainda. Crie um aqui ou selecione fotos na tela Fotos e use ＋ “Adicionar a um álbum”.</p>
  {/if}
  <div class="grade-albuns">
    {#each meus as a (a.id)}
      <a class="album-cartao" href="#/album/{a.id}">
        <div class="capa" style={a.capa_id ? `background-image:url(${miniatura(a.capa_id)})` : ""}>{#if !a.capa_id}<Icone nome="albuns" tamanho={48} />{/if}</div>
        <div class="nome">{a.nome}</div>
        <div class="meta">{numero(a.quantidade)} {a.quantidade === 1 ? "item" : "itens"}{a.inicio ? " · " + periodo(a.inicio, a.fim) : ""}</div>
      </a>
    {/each}
    <button class="album-cartao novo" style="background:none;border:0;padding:0;text-align:left;font-family:inherit" onclick={criar}>
      <div class="capa"><Icone nome="adicionar" tamanho={48} /></div><div class="nome">Criar álbum</div>
    </button>
  </div>

  {#if series.length}
    <h2 class="titulo-secao"><Icone nome="serie" tamanho={20} />Séries e vídeos em sequência</h2>
    <p class="sub">Feitos sozinhos pelo app: vídeos com o mesmo nome e um número (episódio 1, 2, 3…), em ordem crescente.</p>
    <div class="grade-albuns series">
      {#each series as a (a.id)}
        <a class="album-cartao serie" href="#/album/{a.id}">
          <div class="capa" style={a.capa_id ? `background-image:url(${miniatura(a.capa_id, "p")})` : ""}>{#if !a.capa_id}<Icone nome="serie" tamanho={48} />{/if}
            <span class="qtd"><Icone nome="serie" tamanho={14} />{a.quantidade}</span></div>
          <div class="nome" title={a.nome}>{a.nome}</div>
          <div class="meta">{numero(a.quantidade)} episódios{a.duracao_ms ? " · " + duracao(a.duracao_ms) : ""}</div>
        </a>
      {/each}
    </div>
  {/if}
</div>
