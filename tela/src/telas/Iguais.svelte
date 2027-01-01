<script>
  // Fotos quase iguais (Etapa 7.4): a mesma foto em tamanhos diferentes — a original e a cópia do WhatsApp, por exemplo.
  // A melhor fica; as outras vão para a lixeira DO APP (30 dias para voltar).
  import AbasCopias from "../componentes/AbasCopias.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, post, miniatura } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { NOMES, numero, tamanho } from "../lib/util.js";

  let resumo = $state(null), grupos = $state([]), total = $state(0), carregando = $state(true);
  let melhor = $state({}), fica = $state({});         // por grupo: a melhor; por foto: true = fica também

  async function carregar(mais = false) {
    carregando = true;
    try {
      resumo = await api("/api/iguais/resumo");
      const r = await api(`/api/iguais?limite=30&deslocamento=${mais ? grupos.length : 0}`);
      total = r.total;
      grupos = mais ? [...grupos, ...r.grupos] : r.grupos;
      const m = mais ? { ...melhor } : {};
      const f2 = mais ? { ...fica } : {};
      // Do mesmo tamanho e com outro nome: começa como "fica" e você decide.
      for (const g of r.grupos) { m[g.id] = g.fotos[0].id; for (const f of g.fotos) if (!f.melhor && !f.certa) f2[f.id] = true; }
      melhor = m; fica = f2;
    } catch (e) { avisar(e.message); }
    carregando = false;
  }
  $effect(() => { app.versaoDados; carregar(); });
  // Enquanto o app ainda está comparando as fotos, a lista vai crescendo sozinha.
  const procurando = $derived(app.motor && app.motor.progresso && app.motor.progresso.fase === "iguais");

  const saem = (g) => g.fotos.filter((f) => f.id !== melhor[g.id] && !fica[f.id]);
  async function desfazer(ids) { await post("/api/midias/acao", { ids, acao: "restaurar" }); dadosMudaram(); }
  async function limpar(corpo) {
    try {
      const r = await post("/api/iguais/limpar", { ...corpo, confirmar: true });
      dadosMudaram();
      avisar(`${numero(r.fotos)} ${r.fotos === 1 ? "foto foi" : "fotos foram"} para a lixeira do app`, { ms: 9000, rotulo: "Desfazer", acao: () => desfazer(r.ids) });
    } catch (e) { avisar(e.message); }
  }
  async function limparTodas() {
    try {
      const r = await post("/api/iguais/limpar", { todas: true });
      if (!r.fotos) { avisar("Nada para limpar sozinho: confira os grupos um por um."); return; }
      app.dialogo = { tipo: "confirmar", titulo: "Ficar só com a melhor de cada?", botao: "Mandar para a lixeira", perigo: true,
        texto: `${numero(r.fotos)} fotos menores (${tamanho(r.bytes)}) vão para a lixeira do app. A de maior tamanho e qualidade de cada grupo fica.\n\nFavoritos, álbuns e marcadores das menores passam para a que fica. Dá para restaurar por 30 dias na Lixeira.${r.para_olhar ? `\n\n${numero(r.para_olhar)} ${r.para_olhar === 1 ? "grupo tem fotos" : "grupos têm fotos"} do mesmo tamanho: esses ficam para você olhar.` : ""}`,
        aoConfirmar: () => limpar({ todas: true }) };
    } catch (e) { avisar(e.message); }
  }
  async function naoSao(g) {
    try { await post("/api/iguais/nao", { ids: g.fotos.map((f) => f.id) }); grupos = grupos.filter((x) => x.id !== g.id); total--; avisar("Certo, este grupo não aparece mais."); }
    catch (e) { avisar(e.message); }
  }
  const detalhe = (f) => [f.largura && f.altura ? `${f.largura} × ${f.altura}` : "", tamanho(f.tamanho), NOMES.origem[f.origem] && f.origem !== "desconhecida" ? NOMES.origem[f.origem] : ""].filter(Boolean).join(" · ");
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div class="linha-topo">
    <div style="display:flex;align-items:center;gap:8px">
      <button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button>
      <h1 style="margin:0">Fotos quase iguais</h1>
    </div>
    {#if resumo && resumo.grupos}
      <button class="btn perigo-cheio" onclick={limparTodas}><Icone nome="limpeza" tamanho={18} />Ficar só com a melhor de todas · {tamanho(resumo.bytes)}</button>
    {/if}
  </div>
  <p class="sub" style="margin-top:8px">A mesma foto em tamanhos diferentes, como a original e a que foi pelo WhatsApp. O app já marcou a <b>melhor</b> de cada grupo. As outras vão para a <b>lixeira do app</b>, e dá para restaurar por 30 dias.</p>
  <AbasCopias ativa="iguais" iguais={resumo ? resumo.grupos : null} />
  {#if procurando}<p class="meta">Ainda comparando as suas fotos: {app.motor.progresso.atual || ""}. A lista vai crescendo.</p>{/if}
  {#if !carregando && !grupos.length}
    <div class="vazio-linha" style="margin-top:8vh"><h2>Nenhuma foto quase igual</h2><p>{procurando ? "O app ainda está comparando." : "Não há a mesma foto em tamanhos diferentes."}</p></div>
  {/if}
  <div class="grupos-copias">
    {#each grupos as g (g.id)}
      <div class="grupo-iguais">
        <div class="fotos-iguais">
          {#each g.fotos as f (f.id)}
            {@const ehMelhor = melhor[g.id] === f.id}
            <div class="foto-igual" class:melhor={ehMelhor} class:sai={!ehMelhor && !fica[f.id]}>
              <button class="img-igual" title={ehMelhor ? "Esta fica" : "Clique para ficar com esta"} onclick={() => (melhor = { ...melhor, [g.id]: f.id })}><img src={miniatura(f.id, "p")} alt="" loading="lazy" /></button>
              <div class="linha-igual"><span class="etiq {ehMelhor || fica[f.id] ? 'ok' : 'erro'}">{ehMelhor ? "melhor: fica" : fica[f.id] ? "fica também" : "sai"}</span>
                {#if !ehMelhor}<button class="link-sutil" onclick={() => (fica = { ...fica, [f.id]: !fica[f.id] })}>{fica[f.id] ? "Tirar" : "Manter"}</button>{/if}</div>
              <div class="meta">{detalhe(f)}</div>
              <div class="meta caminho-igual" title={`${f.hd}: ${f.caminho}`}>{f.caminho.split("/").pop()}</div>
            </div>
          {/each}
        </div>
        <div class="acoes" style="justify-content:flex-start;margin-top:10px">
          <button class="btn perigo" disabled={!saem(g).length} onclick={() => limpar({ melhor: melhor[g.id], ids: saem(g).map((f) => f.id) })}>
            <Icone nome="lixeira" tamanho={18} />Ficar só com a melhor ({numero(saem(g).length)} {saem(g).length === 1 ? "sai" : "saem"})</button>
          <button class="btn sec" onclick={() => naoSao(g)}>Não são a mesma foto</button>
        </div>
      </div>
    {/each}
  </div>
  {#if grupos.length < total}
    <div style="text-align:center;margin:20px"><button class="btn sec" disabled={carregando} onclick={() => carregar(true)}>Mostrar mais ({numero(total - grupos.length)})</button></div>
  {/if}
</div>
