<script>
  // Ao abrir o app (uma vez por dia): "Neste dia" e datas especiais de hoje ou dos próximos dias.
  import { onMount } from "svelte";
  import { api, miniatura } from "../lib/api.js";
  import { apresentar, ir } from "../lib/estado.svelte.js";
  import { numero, Prefs } from "../lib/util.js";
  import Icone from "./Icone.svelte";

  let aviso = $state(null);
  const hoje = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  onMount(() => {
    if (Prefs.ler("avisos.desligado", false) || Prefs.ler("avisos.ultimoDia", "") === hoje()) return;
    const t = setTimeout(async () => {
      try {
        const r = await api(`/api/avisos?hoje=${hoje()}`);
        if (r.neste_dia.anos.length || r.datas.length) aviso = r;
      } catch { /* sem aviso hoje */ }
    }, 1500);
    return () => clearTimeout(t);
  });
  function fechar() { Prefs.gravar("avisos.ultimoDia", hoje()); aviso = null; }
  function nuncaMais() { Prefs.gravar("avisos.desligado", true); aviso = null; }
  const quando = (f) => f === 0 ? "é hoje!" : f === 1 ? "é amanhã" : `em ${f} dias`;
  function assistir(a) {
    fechar();
    apresentar({ ids: a.ids, titulo: a.rotulo, subtitulo: aviso && aviso.neste_dia.modo === "semana" ? `Nesta semana, em ${a.ano}` : `Neste dia, em ${a.ano}`, chave: "neste-dia" });
  }
</script>

{#if aviso}
  <div class="aviso-dia" role="dialog" aria-label="Lembranças de hoje">
    <div class="aviso-dia-cab"><Icone nome="historia" tamanho={20} /><b>Hoje no Álbum</b><span class="espaco" style="flex:1"></span>
      <button class="icone" title="Fechar" onclick={fechar}><Icone nome="fechar" tamanho={18} /></button></div>
    {#each aviso.datas as dt (dt.id)}
      <div class="aviso-dia-linha"><span class="emoji-dia">{dt.tipo === "aniversario" ? "🎂" : dt.tipo === "casamento" ? "💍" : "⭐"}</span>
        <span><b>{dt.titulo}</b> {quando(dt.faltam)}</span></div>
    {/each}
    {#each aviso.neste_dia.anos as a (a.ano)}
      <button class="aviso-dia-linha clicavel" onclick={() => assistir(a)} title="Assistir">
        {#if a.capa}<span class="mini-dia" style="background-image:url({miniatura(a.capa)})"></span>{/if}
        <span><b>{a.rotulo}</b> · {numero(a.quantidade)} {a.quantidade === 1 ? "foto" : "fotos"}{aviso.neste_dia.modo === "semana" ? " nesta semana" : ""}</span>
        <Icone nome="slides" tamanho={18} />
      </button>
    {/each}
    <div class="aviso-dia-rodape">
      <button class="link-sutil" onclick={nuncaMais}>Não mostrar mais</button>
      <span class="espaco" style="flex:1"></span>
      <button class="btn sec" onclick={() => { fechar(); ir("momentos"); }}>Ver momentos</button>
    </div>
  </div>
{/if}
