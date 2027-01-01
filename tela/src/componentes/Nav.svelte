<script>
  import Icone from "./Icone.svelte";
  import { app } from "../lib/estado.svelte.js";
  const itens = [
    { tela: "fotos", ic: "fotos", nome: "Fotos" },
    { tela: "explorar", ic: "explorar", nome: "Explorar", tambem: ["busca", "parecidas", "textos"] },
    { tela: "pessoas", ic: "pessoa", nome: "Pessoas", tambem: ["pessoa"] },
    { tela: "momentos", ic: "momentos", nome: "Momentos", tambem: ["momento", "periodo", "retrospectiva"] },
    { sep: true },
    { tela: "favoritos", ic: "estrela", nome: "Favoritos" },
    { tela: "albuns", ic: "albuns", nome: "Álbuns", tambem: ["album"] },
    { tela: "pastas", ic: "pasta", nome: "Pastas", tambem: ["pasta"] },
    { tela: "marcadores", ic: "marcador", nome: "Marcadores", tambem: ["marcador"] },
    { tela: "datas", ic: "datas", nome: "Revisar datas", contador: true },
    { tela: "mapa", ic: "mapa", nome: "Mapa e lugares", tambem: ["lugar"] },
    { tela: "arquivo", ic: "arquivar", nome: "Arquivo" },
    { tela: "lixeira", ic: "lixeira", nome: "Lixeira" },
    { tela: "trancada", ic: "cadeado", nome: "Pasta trancada" },
    { sep: true },
    { tela: "celular", ic: "celular", nome: "Importar do celular" },
    { tela: "ferramentas", ic: "ferramentas", nome: "Ferramentas", tambem: ["copias", "iguais", "backup", "limpeza", "sembackup", "ia", "recepcao", "desempenho"] },
    { tela: "bibliotecas", ic: "pastaFechada", nome: "Bibliotecas" },
    { tela: "unidades", ic: "hd", nome: "Unidades e HDs" },
  ];
</script>

<nav>
  {#each itens as it}
    {#if it.sep}<hr />
    {:else if it.breve}
      <a class="breve" href="#/"><span class="ic"><Icone nome={it.ic} tamanho={22} /></span>{it.nome}<span class="etapa">{it.breve}</span></a>
    {:else}
      <a href="#/{it.tela}" class:ativo={app.rota.tela === it.tela || (it.tambem || []).includes(app.rota.tela)}>
        <span class="ic"><Icone nome={it.ic} tamanho={22} /></span>{it.nome}
        {#if it.contador && app.revisar}<span class="contador">{app.revisar > 999 ? "999+" : app.revisar}</span>{/if}
      </a>
    {/if}
  {/each}
  <div class="meta" style="padding:16px 24px;font-size:12px">{app.versao ? `${app.nome || "Álbum"} ${app.versao}` : ""}</div>
</nav>
