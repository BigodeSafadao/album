<script>
  // Uma pessoa: as fotos em que ela aparece. Nome, juntar com outra (quando a IA separou a mesma pessoa em duas),
  // esconder, assistir e criar vídeo.
  import Grade from "../componentes/Grade.svelte";
  import LinhaPessoa from "../componentes/LinhaPessoa.svelte";
  import Icone from "../componentes/Icone.svelte";
  import Revisar from "../componentes/Revisar.svelte";
  import { api, patch, post } from "../lib/api.js";
  import { app, apresentar, avisar, criarVideo, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { numero, Prefs } from "../lib/util.js";

  let { id } = $props();
  let p = $state(null), nome = $state(""), juntando = $state(false), outras = $state([]), filtro = $state("");
  let duvidas = $state(0), talvez = $state(0), revisando = $state(false), calma = $state(false);
  let vista = $state(Prefs.ler("pessoa.vista", "fotos"));
  const ver = (v) => { vista = v; Prefs.gravar("pessoa.vista", v); };
  async function carregar() {
    try { p = await api(`/api/pessoas/${id}`); nome = p.nome || ""; const d = await api(`/api/pessoas/${id}/duvidas?n=1`); duvidas = d.total; talvez = d.talvez; }
    catch (e) { avisar(e.message); ir("pessoas"); }
  }
  $effect(() => { id; app.versaoDados; carregar(); });

  async function salvarNome(juntarSeExistir = false) {
    if (!p || nome.trim() === (p.nome || "")) return;
    try {
      const r = await patch(`/api/pessoas/${id}`, { nome, juntar_se_existir: juntarSeExistir });
      if (r.juntou_em) { avisar(`Juntado com ${nome.trim()}`); dadosMudaram(); ir(`pessoa/${r.juntou_em}`); return; }
      p = r; nome = p.nome || ""; dadosMudaram();
    } catch (e) {
      if (e.status === 409 && e.dados) {
        app.dialogo = { tipo: "confirmar", titulo: `Já existe ${e.dados.nome}`, botao: "Juntar",
          texto: `Esta pessoa e ${e.dados.nome} são a mesma? Juntando, as fotos das duas ficam em ${e.dados.nome}.`,
          aoConfirmar: () => salvarNome(true), aoCancelar: () => { nome = p.nome || ""; } };
      } else { avisar(e.message); nome = p.nome || ""; }
    }
  }
  async function esconder() {
    try {
      p = await patch(`/api/pessoas/${id}`, { oculta: !p.oculta });
      avisar(p.oculta ? "Removida da lista de pessoas" : "Voltou para a lista de pessoas"); dadosMudaram();
    } catch (e) { avisar(e.message); }
  }
  async function abrirJuntar() {
    try { outras = (await api("/api/pessoas?ocultas=true")).pessoas.filter((x) => x.id !== id); juntando = true; filtro = ""; }
    catch (e) { avisar(e.message); }
  }
  function juntarCom(o) {
    app.dialogo = { tipo: "confirmar", titulo: "Juntar as duas?", botao: "Juntar",
      texto: `As fotos de ${o.nome || "“sem nome”"} (${numero(o.fotos)}) passam para ${p.nome || "esta pessoa"}. Use quando a IA separou a mesma pessoa em duas.`,
      aoConfirmar: async () => {
        try { await post(`/api/pessoas/${id}/juntar`, { outra: o.id }); juntando = false; avisar("Juntadas"); dadosMudaram(); }
        catch (e) { avisar(e.message); }
      } };
  }
  const visiveis = $derived(outras.filter((o) => !filtro.trim() || (o.nome || "sem nome").toLowerCase().includes(filtro.trim().toLowerCase())));
  function fecharComEsc(e) { if (juntando && e.key === "Escape" && !app.dialogo) { e.stopPropagation(); juntando = false; } }
  const titulo = () => p && (p.nome || "Sem nome");
</script>

<svelte:window onkeydowncapture={fecharComEsc} />

<div class="cab-pagina">
  <button class="icone" title="Voltar para Pessoas" onclick={() => ir("pessoas")}><Icone nome="voltar" /></button>
  {#if p}
    <span class="circulo-cab">{#if p.capa}<img src="/api/rostos/{p.capa}/imagem" alt="" />{/if}</span>
    <input class="titulo-editavel" bind:value={nome} placeholder="Adicionar nome" maxlength="60" title="Clique para dar ou mudar o nome"
           onblur={() => salvarNome()} onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") { nome = p.nome || ""; e.currentTarget.blur(); } }} />
    <span class="sub">{numero(p.fotos)} {p.fotos === 1 ? "foto" : "fotos"}{p.oculta ? " · removida da lista" : ""}</span>
    <span class="espaco"></span>
    {#if duvidas}<button class="btn sec" title="Rostos parecidos que a IA não teve certeza" onclick={() => { calma = false; revisando = true; }}><Icone nome="ajuda" tamanho={20} />Revisar {numero(duvidas)}</button>{/if}
    {#if talvez}<button class="btn sec" title="Os que você marcou com “?”" onclick={() => { calma = true; revisando = true; }}>Em dúvida {numero(talvez)}</button>{/if}
    <button class="btn" onclick={() => apresentar({ fonte: "pessoa:" + id, titulo: titulo(), chave: "pessoa:" + id })}><Icone nome="slides" tamanho={20} />Assistir</button>
    <button class="btn sec" onclick={() => criarVideo({ fonte: "pessoa:" + id, chave: "pessoa:" + id, titulo: titulo() })}><Icone nome="filme" tamanho={20} />Criar vídeo</button>
    <button class="icone" title="Juntar com outra pessoa (a IA separou a mesma pessoa em duas)" onclick={abrirJuntar}><Icone nome="pessoa" /></button>
    <button class="icone" title={p.oculta ? "Voltar para a lista de Pessoas" : "Remover da lista de Pessoas (não conheço)"} onclick={esconder}><Icone nome={p.oculta ? "olho" : "olhoFechado"} /></button>
  {/if}
</div>
<div class="abas abas-pessoa">
  <button class:ativa={vista === "fotos"} onclick={() => ver("fotos")}>Fotos</button>
  <button class:ativa={vista === "linha"} onclick={() => ver("linha")}>Linha do tempo</button>
</div>
{#key id}
  {#if vista === "linha"}<LinhaPessoa {id} nome={p && p.nome} />{:else}
  <Grade fonte={"pessoa:" + id} topo={112} ativa={!app.escolhendo && !juntando && !revisando} vazioTitulo="Nenhuma foto"
         vazioTexto="As fotos desta pessoa foram para a lixeira ou para a pasta trancada." />
  {/if}
{/key}

{#if revisando}<Revisar {calma} base={"/api/pessoas/" + id} rosto pergunta={`É ${p.nome || "esta pessoa"}?`} aoFechar={() => (revisando = false)} />{/if}
{#if juntando}
  <div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) juntando = false; }}>
    <div class="modal" style="width:min(620px,94vw)" role="dialog" aria-modal="true">
      <div class="m-cab"><h3>Juntar com…</h3><div class="caminho">Escolha a pessoa que é a mesma que {p.nome || "esta"}. As fotos dela vêm para cá.</div></div>
      <div style="padding:0 24px"><input class="campo" style="width:100%" placeholder="Procurar pelo nome" bind:value={filtro} /></div>
      <div class="grade-pessoas pequena">
        {#each visiveis as o (o.id)}
          <button class="cartao-pessoa" onclick={() => juntarCom(o)}>
            <span class="circulo-grande">{#if o.capa}<img src="/api/rostos/{o.capa}/imagem" alt="" loading="lazy" />{/if}</span>
            <b>{o.nome || "Sem nome"}</b><small>{numero(o.fotos)} fotos</small>
          </button>
        {:else}<p class="meta" style="padding:12px 24px">Nenhuma outra pessoa.</p>{/each}
      </div>
      <div class="m-rodape"><button class="btn sec" onclick={() => (juntando = false)}>Fechar</button></div>
    </div>
  </div>
{/if}

<style>
  .abas-pessoa { position: absolute; top: 64px; left: 0; right: 0; padding-top: 2px; }
</style>
