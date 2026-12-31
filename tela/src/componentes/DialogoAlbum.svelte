<script>
  // "Adicionar ao álbum": escolher um álbum existente ou criar um novo.
  import { onMount } from "svelte";
  import { api, post, miniatura } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";
  import Icone from "./Icone.svelte";

  const d = app.dialogo;   // { tipo: "album", ids, aoTerminar }
  let albuns = $state([]);
  let novo = $state("");
  let criando = $state(false);

  onMount(async () => { try { albuns = await api("/api/albuns"); } catch (e) { avisar(e.message); } });

  async function escolher(album) {
    const r = await post(`/api/albuns/${album.id}/adicionar`, { ids: d.ids });
    terminar(`${numero(r.adicionadas)} adicionada(s) a "${album.nome}"`, album.id);
  }
  async function criar() {
    const album = await post("/api/albuns", { nome: novo, ids: d.ids });
    terminar(`Álbum "${album.nome}" criado com ${numero(album.quantidade)} item(ns)`, album.id);
  }
  function terminar(texto, id) {
    app.dialogo = null;
    d.aoTerminar && d.aoTerminar();
    dadosMudaram();
    avisar(texto, { rotulo: "Abrir álbum", acao: () => ir("album/" + id) });
  }
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.dialogo = null; }}>
  <div class="modal" style="width:min(460px,92vw)" role="dialog" aria-modal="true">
    <div class="m-cab"><h3>Adicionar a um álbum</h3><div class="caminho">{numero(d.ids.length)} item(ns) selecionado(s)</div></div>
    <div class="lista-albuns">
      {#if criando}
        <form style="display:flex;gap:8px;padding:8px 10px" onsubmit={(e) => { e.preventDefault(); criar(); }}>
          <!-- svelte-ignore a11y_autofocus -->
          <input class="campo" placeholder="Nome do álbum" bind:value={novo} autofocus />
          <button class="btn" type="submit">Criar</button>
        </form>
      {:else}
        <button onclick={() => (criando = true)}><span class="mini"><Icone nome="adicionar" /></span>Novo álbum</button>
      {/if}
      {#each albuns as a (a.id)}
        <button onclick={() => escolher(a)}>
          <span class="mini" style={a.capa_id ? `background-image:url(${miniatura(a.capa_id)})` : ""}>{#if !a.capa_id}<Icone nome="albuns" />{/if}</span>
          <span><div>{a.nome}</div><div class="meta">{numero(a.quantidade)} item(ns)</div></span>
        </button>
      {/each}
    </div>
    <div class="m-rodape"><button class="btn sec" onclick={() => (app.dialogo = null)}>Cancelar</button></div>
  </div>
</div>
