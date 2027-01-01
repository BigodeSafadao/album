<script>
  // Aprimorar fotos com IA: o que o app faz sozinho com a janela fechada.
  import { onDestroy } from "svelte";
  import Icone from "./Icone.svelte";
  import { apagar, api, patch } from "../lib/api.js";
  import { app, avisar } from "../lib/estado.svelte.js";
  import { numero, Prefs, tamanho } from "../lib/util.js";
  let s = $state(null), sozinha = $state(Prefs.ler("aprimorada.sozinha", false));
  const ler = () => api("/api/aprimorar").then((r) => (s = r)).catch(() => {});
  ler();
  const t = setInterval(ler, 15000);
  onDestroy(() => clearInterval(t));
  async function mudar(c) { try { s = await patch("/api/aprimorar", c); } catch (e) { avisar(e.message); ler(); } }
  function apagarTodas() {
    app.dialogo = { tipo: "confirmar", titulo: "Apagar as versões aprimoradas?", texto: "As fotos originais continuam iguais. Dá para aprimorar de novo quando quiser.",
      botao: "Apagar", perigo: true, aoConfirmar: async () => { s = await apagar("/api/aprimorar"); avisar("Versões aprimoradas apagadas"); } };
  }
</script>

{#if s}
  <div class="cartao ia-cartao" style="margin-top:16px">
    <h3 style="margin-top:0"><Icone nome="varinha" tamanho={20} /> Aprimorar fotos</h3>
    <p class="meta">Na foto aberta, clique na varinha (ou aperte Q). A IA aumenta a resolução até 4K, tira granulado e melhora luz e contraste.
      Ela desenha detalhes que não estavam na foto, por isso a original sempre fica guardada.</p>
    <label class="linha-ia"><input type="checkbox" checked={s.segundo_plano} onchange={(e) => mudar({ segundo_plano: e.currentTarget.checked })} />
      <div>Aprimorar as outras aos poucos, com a janela fechada
        <div class="meta">Vem desligado. Por ordem de chegada, começando pelas que têm menos de 4 mil pixels. Prints e fotos com texto ficam de fora, porque a IA entorta letras.</div></div></label>
    <label class="linha-ia"><input type="checkbox" bind:checked={sozinha} onchange={() => Prefs.gravar("aprimorada.sozinha", sozinha)} />
      <div>Abrir já na versão aprimorada, quando ela existir</div></label>
    <div class="meta" style="margin:10px 0">{numero(s.feitas)} prontas · faltam {numero(s.faltam)} · {tamanho(s.bytes)} de
      <select class="dias-lixeira" value={String(s.gb)} onchange={(e) => mudar({ gb: +e.currentTarget.value })} aria-label="Espaço máximo">
        {#each [...new Set([5, 10, 20, 50, 100, s.gb])].sort((a, b) => a - b) as g}<option value={String(g)}>{g} GB</option>{/each}</select>
      {#if s.segundos} · em média {numero(Math.round(s.segundos))} s por foto{/if}{#if s.onde} · {s.onde}{/if}</div>
    {#if s.feitas + s.faltam}<div class="progresso"><div style="width:{((s.feitas / (s.feitas + s.faltam)) * 100).toFixed(1)}%"></div></div>{/if}
    {#if s.feitas}<div class="acoes" style="justify-content:flex-start"><button class="btn sec" onclick={apagarTodas}>Apagar as versões aprimoradas</button></div>{/if}
  </div>
{/if}
