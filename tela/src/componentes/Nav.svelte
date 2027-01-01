<script>
  import { tick } from "svelte";
  import Icone from "./Icone.svelte";
  import { app } from "../lib/estado.svelte.js";
  import { Prefs } from "../lib/util.js";
  const itens = [
    { tela: "inicio", ic: "inicio", nome: "Início" },
    { tela: "fotos", ic: "fotos", nome: "Fotos" },
    { tela: "explorar", ic: "explorar", nome: "Explorar", tambem: ["busca", "parecidas", "textos", "item", "colecao"] },
    { tela: "pessoas", ic: "pessoa", nome: "Pessoas", tambem: ["pessoa"] },
    { tela: "momentos", ic: "momentos", nome: "Momentos", tambem: ["momento", "periodo", "retrospectiva"] },
    { tela: "albuns", ic: "albuns", nome: "Álbuns", tambem: ["album", "favoritos", "pastas", "pasta", "marcadores", "marcador"] },
    { tela: "mapa", ic: "mapa", nome: "Mapa", tambem: ["lugar"] },
    { sep: true },
    { tela: "ferramentas", ic: "ferramentas", nome: "Ferramentas",
      tambem: ["copias", "iguais", "backup", "limpeza", "sembackup", "ia", "recepcao", "desempenho", "datas", "celular", "bibliotecas", "privacidade"] },
  ];
  const mais = [
    { tela: "arquivo", ic: "arquivar", nome: "Arquivo" },
    { tela: "lixeira", ic: "lixeira", nome: "Lixeira" },
    { tela: "trancada", ic: "cadeado", nome: "Pasta trancada" },
  ];
  const ativo = (it) => app.rota.tela === it.tela || (it.tambem || []).includes(app.rota.tela);
  let aberto = $state(Prefs.ler("menu.mais", false));
  const noMais = $derived(mais.some(ativo));
  $effect(() => { if (noMais) aberto = true; });
  function alternar() { aberto = !aberto; Prefs.gravar("menu.mais", aberto); }

  // A marca azul desliza até o item escolhido, em vez de piscar de um para outro.
  let nav, marca = $state(null);
  async function posicionar() {
    await tick();
    const a = nav && nav.querySelector("a.ativo, .mais-nav.ativo");
    if (a) marca = nav.scrollTop + a.getBoundingClientRect().top - nav.getBoundingClientRect().top;
  }
  $effect(() => { app.rota.tela; aberto; posicionar(); });
</script>

<nav bind:this={nav} ontransitionend={(e) => { if (e.target.classList.contains("grupo-mais")) posicionar(); }}>
  {#if marca !== null}<span class="marca-nav" style="transform:translateY({marca}px)"></span>{/if}
  {#each itens as it}
    {#if it.sep}<hr />
    {:else}
      <a href="#/{it.tela}" class:ativo={ativo(it)}><span class="ic"><Icone nome={it.ic} tamanho={22} /></span>{it.nome}</a>
    {/if}
  {/each}
  <button class="mais-nav" class:ativo={noMais && !aberto} aria-expanded={aberto} onclick={alternar}>
    <span class="ic"><Icone nome="mais" tamanho={22} /></span>Mais<span class="seta-mais" class:aberta={aberto}><Icone nome="proxima" tamanho={18} /></span></button>
  <div class="grupo-mais" class:aberto inert={!aberto}><div>
    {#each mais as it}
      <a href="#/{it.tela}" class:ativo={ativo(it)}><span class="ic"><Icone nome={it.ic} tamanho={20} /></span>{it.nome}</a>
    {/each}
  </div></div>
  <div class="meta" style="padding:16px 24px;font-size:12px">{app.versao ? `${app.nome || "Álbum"} ${app.versao}` : ""}</div>
</nav>
