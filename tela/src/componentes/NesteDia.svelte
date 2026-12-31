<script>
  // "Neste dia": faixa no alto de Fotos com as fotos do mesmo dia em anos anteriores.
  import { onMount } from "svelte";
  import { api, miniatura } from "../lib/api.js";
  import { apresentar } from "../lib/estado.svelte.js";
  import { Prefs } from "../lib/util.js";
  import Icone from "./Icone.svelte";

  let { altura = $bindable(0) } = $props();
  let dados = $state(null);
  const hoje = new Date().toLocaleDateString("sv-SE");    // AAAA-MM-DD no fuso do PC

  onMount(async () => {
    if (Prefs.ler("nesteDia.escondido", "") === hoje) return;
    try {
      const r = await api(`/api/momentos/neste-dia?hoje=${hoje}`);
      if (r.anos.length) { dados = r; altura = 176; }
    } catch (e) {}
  });
  function esconder() { Prefs.gravar("nesteDia.escondido", hoje); dados = null; altura = 0; }
  const abrir = (a) => apresentar({ ids: a.ids, titulo: a.rotulo, subtitulo: dados.modo === "dia" ? `Neste dia, em ${a.ano}` : `Nesta semana, em ${a.ano}`, chave: "neste-dia" });
</script>

{#if dados}
  <div class="neste-dia" style="height:{altura}px">
    <div class="cab-neste-dia">
      <span><Icone nome="historia" tamanho={18} />{dados.modo === "dia" ? "Neste dia" : "Nesta semana"}</span>
      <button class="icone pequeno" title="Esconder hoje" onclick={esconder}><Icone nome="fechar" tamanho={18} /></button>
    </div>
    <div class="cartoes-neste-dia">
      {#each dados.anos as a (a.ano)}
        <button class="lembranca" style="background-image:url({miniatura(a.capa_id, 'p')})" onclick={() => abrir(a)}>
          <span class="txt"><b>{a.rotulo}</b><small>{a.total} {a.total === 1 ? "foto" : "fotos"}</small></span>
        </button>
      {/each}
    </div>
  </div>
{/if}
