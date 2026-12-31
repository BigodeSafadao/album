<script>
  // v0.9.0: aviso de versão nova (o motor procura sozinho no GitHub) e o "Atualizar agora", que reinicia o app
  // já na versão nova. Também mostra, uma vez, como foi a última atualização.
  import { onMount } from "svelte";
  import { api, post } from "../lib/api.js";
  import { app, avisar } from "../lib/estado.svelte.js";
  import Icone from "./Icone.svelte";

  let info = $state(null);
  let dispensada = $state("");          // "Depois": some até abrir o app de novo
  let reabrindo = $state(null);         // { para, desde }
  let pedindo = $state(false);

  async function ler() {
    if (reabrindo) return;
    try { info = await api("/api/atualizacao"); app.atualizacao = info; } catch (e) { /* motor fora: o App avisa */ }
  }
  onMount(() => {
    ler();
    const t = setInterval(ler, 60000);
    // Logo depois de abrir (ou de reabrir pela atualização), olha a cada 3 s por 2 min: o "Atualizado para…"
    // aparece assim que o ajudante confirma, sem esperar o minuto inteiro (v0.9.3).
    const rapido = setInterval(() => { if (!(info && info.resultado)) ler(); }, 3000);
    const fimRapido = setTimeout(() => clearInterval(rapido), 120000);
    const ouvir = () => ler();
    window.addEventListener("atualizacao-mudou", ouvir);
    return () => { clearInterval(t); clearInterval(rapido); clearTimeout(fimRapido); window.removeEventListener("atualizacao-mudou", ouvir); };
  });

  let fase = $derived(info ? info.estado : "parado");
  let ocupado = $derived(["baixando", "conferindo", "reiniciando"].includes(fase));
  let mostrar = $derived(!!(info && info.nova && (dispensada !== info.nova.versao || ocupado || fase === "erro")));

  async function atualizar() {
    pedindo = true;
    try {
      info = await post("/api/atualizacao/instalar");
      acompanhar();
    } catch (e) { avisar(e.message, { ms: 8000 }); }
    pedindo = false;
  }

  // Durante o download e a troca: lê o andamento; quando o motor fecha, espera o novo e recarrega a tela.
  async function acompanhar() {
    const para = info && info.nova ? info.nova.versao : "";
    const atual = info ? info.atual : "";
    while (true) {
      await new Promise((r) => setTimeout(r, 800));
      try {
        const r = await fetch("/api/atualizacao", { cache: "no-store" });
        if (!r.ok) break;
        info = await r.json();
        if (info.estado === "erro" || info.estado === "parado") return;
        if (info.estado === "reiniciando") break;
      } catch (e) { break; }
    }
    window.__atualizando = true;            // o aviso "motor fechado" não aparece: é de propósito
    reabrindo = { para, desde: Date.now() };
    let caiu = false;
    while (true) {
      await new Promise((r) => setTimeout(r, 1500));
      try {
        const r = await fetch("/api/saude", { cache: "no-store" });
        if (!r.ok) { caiu = true; continue; }
        const s = await r.json();
        if (s.versao !== atual || caiu) { location.reload(); return; }
      } catch (e) { caiu = true; }
    }
  }

  async function resultadoVisto() {
    const r = info && info.resultado;
    if (info) info = { ...info, resultado: null };
    if (r) await post("/api/atualizacao/resultado-visto").catch(() => {});
  }
  const pct = (p) => (p == null ? "" : ` ${Math.round(p * 100)}%`);
</script>

{#if reabrindo}
  <div class="motor-fechado" role="alertdialog" aria-live="assertive">
    <div class="caixa-motor">
      <h2>Atualizando o Álbum…</h2>
      <p>Trocando para a versão <b>{reabrindo.para}</b>. O app reabre sozinho em instantes — não precisa fazer nada.</p>
      <p class="meta">Se as bibliotecas mudaram, pode levar alguns minutos. Suas fotos e o que você organizou não são mexidos.</p>
    </div>
  </div>
{:else if info && info.resultado}
  {@const r = info.resultado}
  <div class="aviso-dia aviso-atualizacao" role="dialog" aria-label="Atualização">
    <div class="aviso-dia-cab"><Icone nome="atualizar" tamanho={20} />
      <b>{r.ok ? `Atualizado para a versão ${r.para}` : `A atualização para a ${r.para} não deu certo`}</b>
      <span class="espaco" style="flex:1"></span>
      <button class="icone" title="Fechar" onclick={resultadoVisto}><Icone nome="fechar" tamanho={18} /></button></div>
    {#if r.ok}
      {#if r.notas && r.notas.length}<ul class="notas-at">{#each r.notas as n}<li>{n}</li>{/each}</ul>{/if}
    {:else}
      <p class="meta">Motivo: {r.motivo}. Voltei para a versão {r.de}, que continua funcionando. Dá para tentar de novo depois.</p>
    {/if}
    <div class="aviso-dia-rodape"><span class="espaco" style="flex:1"></span><button class="btn" onclick={resultadoVisto}>Ok</button></div>
  </div>
{:else if mostrar}
  {@const n = info.nova}
  <div class="aviso-dia aviso-atualizacao" role="dialog" aria-label="Versão nova">
    <div class="aviso-dia-cab"><Icone nome="atualizar" tamanho={20} /><b>Saiu a versão {n.versao} do Álbum</b>
      <span class="espaco" style="flex:1"></span>
      {#if !ocupado}<button class="icone" title="Depois" onclick={() => (dispensada = n.versao)}><Icone nome="fechar" tamanho={18} /></button>{/if}</div>
    <div class="meta">Você está na {info.atual}.</div>
    {#if n.notas && n.notas.length}<ul class="notas-at">{#each n.notas as x}<li>{x}</li>{/each}</ul>{/if}
    {#if fase === "erro" && info.erro}<div class="alerta-f">{info.erro}</div>{/if}
    <div class="aviso-dia-rodape">
      {#if ocupado}
        <span class="meta">{fase === "baixando" ? `Baixando…${pct(info.progresso)}` : fase === "conferindo" ? "Conferindo os arquivos…" : "Reiniciando…"}</span>
      {:else}
        <button class="link-sutil" onclick={() => (dispensada = n.versao)}>Depois</button>
        <span class="espaco" style="flex:1"></span>
        <button class="btn" disabled={pedindo} onclick={atualizar}>Atualizar agora</button>
      {/if}
    </div>
  </div>
{/if}
