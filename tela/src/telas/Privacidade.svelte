<script>
  // Ferramentas → Privacidade: as fotos que a IA achou íntimas. Embaçadas; você confere, e as respostas ensinam a IA.
  import Icone from "../componentes/Icone.svelte";
  import { api, miniatura, patch, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { moverParaTrancada } from "../lib/selecao.js";
  import { numero } from "../lib/util.js";

  const PAGINA = 48;
  let s = $state(null), vista = $state("conferir"), fotos = $state([]), mostrar = $state(false), espiando = $state(null), ocupado = $state(false), carregou = $state(false), pedido = 0;
  async function carregar() {
    const meu = ++pedido;
    try {
      const [r, f] = await Promise.all([api("/api/privacidade"), api(`/api/privacidade/fotos?vista=${vista}&n=${PAGINA}`)]);
      if (meu !== pedido) return;
      s = r; fotos = f.fotos; carregou = true;
    } catch (e) { avisar(e.message); }
  }
  $effect(() => { app.versaoDados; vista; carregar(); });
  const VISTAS = [["conferir", "Para conferir"], ["intimas", "Íntimas"], ["nao", "Não são"], ["pasta", "Por cuidado"]];
  const TEXTO = {
    conferir: "A IA desconfia destas. A nota é o quanto ela acha que é íntima.",
    intimas: "Você confirmou. Elas nunca aparecem no Início, nas histórias nem em Descobrir.",
    nao: "Você disse que não são. Podem aparecer normalmente.",
    pasta: "A IA ficou em dúvida, ou quase tudo na mesma pasta é íntimo. Por cuidado, ficam de fora também.",
  };

  async function responder(ids, sim) {
    if (ocupado || !ids.length) return;
    ocupado = true;
    try {
      await post("/api/privacidade/responder", { ids, sim });
      fotos = fotos.filter((f) => !ids.includes(f.id));
      avisar(sim === null ? "Voltou para conferir" : `${ids.length === 1 ? "Marcada" : `${numero(ids.length)} marcadas`} como ${sim ? "íntima" : "não íntima"}${ids.length === 1 ? "" : "s"}`, sim === null ? {} : {
        rotulo: "Desfazer", acao: async () => { await post("/api/privacidade/responder", { ids, sim: null }); carregar(); } });
      if (fotos.length < 12) await carregar(); else s = await api("/api/privacidade");
    } catch (e) { avisar(e.message); }
    ocupado = false;
  }
  async function trancar() {
    try { moverParaTrancada(await api("/api/privacidade/ids"), carregar); } catch (e) { avisar(e.message); }
  }
  async function ligar(ligada) {
    try { s = await patch("/api/privacidade", { ligada }); setTimeout(dadosMudaram, 6000); } catch (e) { avisar(e.message); }
  }
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div style="display:flex;align-items:center;gap:8px">
    <button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button>
    <h1 style="margin:0">Privacidade</h1>
  </div>
  <p class="sub" style="margin-top:8px;max-width:70ch">As fotos íntimas continuam em Fotos, mas não aparecem no Início, nas histórias nem em Descobrir. A IA olha tudo aqui no seu PC: nenhuma foto sai dele.</p>

  {#if s}
    <label class="linha-ia"><input type="checkbox" checked={s.ligada} onchange={(e) => ligar(e.currentTarget.checked)} /><div>Separar as fotos íntimas</div></label>
    {#if s.situacao === "sem_ia"}
      <p class="aviso-priv">Para isso funcionar, a <a href="#/ia">inteligência artificial</a> precisa estar ligada.</p>
    {:else if s.situacao === "preparando"}
      <p class="aviso-priv">A IA está dando as primeiras notas. Volte daqui a um minuto.</p>
    {:else if s.ligada}
      {#if s.nao_lidos.video || s.nao_lidos.foto}
        <p class="aviso-priv"><Icone nome="info" tamanho={20} /><span>A IA ainda não leu {[s.nao_lidos.video && `${numero(s.nao_lidos.video)} vídeos`, s.nao_lidos.foto && `${numero(s.nao_lidos.foto)} fotos`].filter(Boolean).join(" e ")}. Até ler, ficam de fora do Início também.</span></p>
      {/if}
      <div class="abas" style="padding:14px 0 6px">
        {#each VISTAS as [id, nome] (id)}<button class:ativa={vista === id} onclick={() => { vista = id; fotos = []; carregou = false; espiando = null; }}>{nome} ({numero(s[id])})</button>{/each}
      </div>
      <p class="meta">{TEXTO[vista]}</p>
      {#if fotos.length}
        <div class="barra-priv">
          <button class="btn sec" onclick={() => (mostrar = !mostrar)}><Icone nome="olho" tamanho={18} />{mostrar ? "Embaçar" : "Mostrar as imagens"}</button>
          <span style="flex:1"></span>
          {#if vista === "intimas"}<button class="btn" onclick={trancar}><Icone nome="cadeado" tamanho={18} />Guardar todas na Pasta trancada</button>
          {:else if vista !== "nao"}
            <button class="btn sec" disabled={ocupado} onclick={() => responder(fotos.map((f) => f.id), false)}>Nenhuma destas {fotos.length} é</button>
            <button class="btn" disabled={ocupado} onclick={() => responder(fotos.map((f) => f.id), true)}>Todas estas {fotos.length} são</button>{/if}
        </div>
        <div class="grade-priv">
          {#each fotos as f (f.id)}
            <div class="item-priv" class:aberta={mostrar || espiando === f.id}>
              <button class="img-priv" title={mostrar ? "" : "Clique para ver"} onclick={() => (espiando = espiando === f.id ? null : f.id)} aria-label="Ver ou embaçar"><img src={miniatura(f.id)} alt="" loading="lazy" draggable="false" />
                {#if f.video}<span class="marca-video"><Icone nome="play" tamanho={18} /></span>{/if}{#if vista === "conferir"}<span class="nota">{f.nota}%</span>{/if}</button>
              <div class="resp">
                {#if vista === "conferir" || vista === "pasta"}
                  <button disabled={ocupado} onclick={() => responder([f.id], false)}>Não é</button><button class="sim" disabled={ocupado} onclick={() => responder([f.id], true)}>É íntima</button>
                {:else}<button disabled={ocupado} onclick={() => responder([f.id], vista === "nao")}>{vista === "nao" ? "É íntima" : "Não é"}</button>{/if}
              </div>
            </div>
          {/each}
        </div>
        {#if s[vista] > fotos.length}<p class="meta" style="text-align:center">Mostrando {fotos.length} de {numero(s[vista])}. Conforme você responde, vêm as próximas.</p>{/if}
      {:else if carregou}<p class="meta" style="padding:30px 0">{vista === "conferir" ? "Nada para conferir agora." : "Nenhuma foto aqui."}</p>{/if}
    {/if}
  {/if}
</div>

<style>
  .aviso-priv { display: flex; gap: 10px; align-items: center; background: var(--painel); border: 1px solid var(--borda); border-radius: 14px; padding: 14px 18px; max-width: 760px; margin: 16px 0 0; line-height: 1.45; }
  .aviso-priv :global(.ic-svg) { flex: none; color: var(--suave); }
  .barra-priv { display: flex; gap: 10px; flex-wrap: wrap; margin: 12px 0 16px; }
  .barra-priv .btn { display: inline-flex; gap: 8px; align-items: center; }
  .grade-priv { display: grid; grid-template-columns: repeat(auto-fill, minmax(168px, 1fr)); gap: 14px; }
  .item-priv { border-radius: 16px; overflow: hidden; background: var(--painel); border: 1px solid var(--borda); }
  .img-priv { position: relative; display: block; width: 100%; aspect-ratio: 1; border: 0; padding: 0; overflow: hidden; cursor: pointer; background: var(--placeholder); }
  .img-priv img { width: 100%; height: 100%; object-fit: cover; filter: blur(22px); transform: scale(1.15); transition: filter .3s, transform .3s; display: block; }
  .aberta .img-priv img { filter: none; transform: none; }
  .nota, .marca-video { position: absolute; top: 8px; background: rgba(0,0,0,.65); color: #fff; border-radius: 10px; padding: 3px 9px; font-size: 13px; font-variant-numeric: tabular-nums; } .nota { right: 8px; } .marca-video { left: 8px; padding: 3px 5px; display: grid; }
  .resp { display: flex; } .resp button { flex: 1; border: 0; background: transparent; color: var(--suave); font: inherit; font-size: 14px; padding: 11px 4px; cursor: pointer; transition: background .15s, color .15s; }
  .resp button:hover { background: var(--hover); color: var(--texto); } .resp .sim { color: var(--destaque); border-left: 1px solid var(--borda); }
</style>
