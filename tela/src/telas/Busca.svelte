<script>
  // Resultados da busca por texto ("praia") ou das fotos parecidas com uma foto. Tudo feito pela IA no próprio PC.
  import { onDestroy } from "svelte";
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, miniatura } from "../lib/api.js";
  import { app, apresentar, criarVideo, ir } from "../lib/estado.svelte.js";
  import { numero, Prefs } from "../lib/util.js";

  let { q = "", parecidasDe = null } = $props();
  const fonteBusca = parecidasDe ? `parecidas:${parecidasDe}` : `busca:${q}`;
  let resumo = $state(null), erro = $state(null), status = $state(null);
  let ordem = $state(Prefs.ler("busca.ordem", "relevancia"));
  function mudarOrdem(e) { ordem = e.currentTarget.value; Prefs.gravar("busca.ordem", ordem); }

  // Trocou de busca antes de esta terminar: larga esta (a resposta atrasada não aparece por cima da nova).
  const largar = new AbortController();
  onDestroy(() => largar.abort());
  let demorando = $state(false);
  async function carregar() {
    const aviso = setTimeout(() => (demorando = true), 2500);
    try {
      resumo = await api(parecidasDe ? `/api/parecidas/${parecidasDe}` : `/api/busca?q=${encodeURIComponent(q)}`, { signal: largar.signal });
      erro = null;
    } catch (e) {
      if (e.name === "AbortError") return; erro = { status: e.status, texto: e.message }; resumo = null; }
    finally { clearTimeout(aviso); demorando = false; }
    api("/api/ia").then((r) => (status = r)).catch(() => {});
  }
  $effect(() => { app.versaoDados; carregar(); });
  // A primeira resposta vem do modelo rápido; o grande abre atrás e a lista melhora sozinha.
  let refinos = $state(0), tentativas = 0, relogio;
  $effect(() => {
    if (!resumo || !resumo.refinando || tentativas > 40) return;
    relogio = setTimeout(async () => {
      tentativas++;
      try {
        const r = await api(`/api/busca?q=${encodeURIComponent(q)}`, { signal: largar.signal });
        resumo = r;
        if (!r.refinando) refinos++;
      } catch (e) {}
    }, 1500);
    return () => clearTimeout(relogio);
  });
  // Enquanto a IA ainda lê as fotos, os resultados vão melhorando sozinhos.
  $effect(() => { const n = Math.floor(app.novidades / 10); if (n && status && status.fotos.feitas < status.fotos.total) carregar(); });

  // Escreveu o nome de uma pessoa ("Ana"): mostra as fotos dela, por data.
  const pessoa = $derived(resumo && resumo.pessoa);
  const item = $derived(resumo && resumo.item);          // "minha moto": o item que você ensinou
  const fonte = $derived(pessoa ? `pessoa:${pessoa.id}` : item ? `item:${item.id}` : fonteBusca);
  const ordemGrade = $derived(pessoa ? "" : ordem);
  const temChips = $derived(!!(resumo && ((resumo.pessoas && resumo.pessoas.length) || (resumo.itens && resumo.itens.length) || (resumo.lugares && resumo.lugares.length))));
  const titulo = parecidasDe ? "Fotos parecidas" : `“${q}”`;
  const lendo = $derived(status && status.ligada && status.fotos.total && status.fotos.feitas + status.fotos.erros < status.fotos.total);
</script>

<div class="cab-pagina">
  {#if parecidasDe}
    <button class="icone" title="Voltar" onclick={() => history.back()}><Icone nome="voltar" /></button>
    <img class="foto-origem" src={miniatura(parecidasDe, "p")} alt="" />
  {/if}
  <h1>{titulo}</h1>
  {#if resumo && resumo.refinando}<span class="giro pequeno" title="A IA reforçada está conferindo: a lista vai melhorar"></span>{/if}
  {#if resumo}<span class="sub">{numero(resumo.total)} {resumo.total === 1 ? "resultado" : "resultados"}{resumo.no_texto ? ` · ${numero(resumo.no_texto)} com “${q}” escrito na foto (primeiro)` : ""}{lendo ? ` · a IA ainda está lendo as fotos (${numero(status.fotos.feitas)} de ${numero(status.fotos.total)}): os resultados vão melhorando` : ""}</span>{/if}
  <span class="espaco"></span>
  {#if resumo && resumo.total}
    {#if !pessoa}<select class="dias-lixeira" value={ordem} onchange={mudarOrdem} aria-label="Ordem dos resultados" title="Ordem dos resultados">
      <option value="relevancia">Mais parecidas primeiro</option>
      <option value="">Por data</option>
    </select>{/if}
    <button class="btn" onclick={() => apresentar({ fonte, titulo: parecidasDe ? "Fotos parecidas" : q, chave: "busca" })}><Icone nome="slides" tamanho={20} />Assistir</button>
    <button class="btn sec" onclick={() => criarVideo({ fonte, chave: "busca", titulo: parecidasDe ? "" : q })}><Icone nome="filme" tamanho={20} />Criar vídeo</button>
  {/if}
</div>

{#if !resumo && !erro}
  <div class="procurando"><span class="giro"></span>
    <p>Procurando{parecidasDe ? " fotos parecidas" : ` “${q}”`}…</p>
    {#if demorando}<p class="meta">A IA está abrindo. Só a primeira busca demora; as próximas são rápidas.</p>{/if}
  </div>
{/if}
{#if temChips}
  <div class="chips-pessoas-busca">
    {#each resumo.itens || [] as i (i.id)}
      <a class="chip-pessoa" class:ativa={item && item.id === i.id} href="#/item/{i.id}">{#if i.capa}<img src={miniatura(i.capa)} alt="" />{/if}
        <span><b>{i.nome}</b><small>{numero(i.fotos)} fotos</small></span></a>
    {/each}
    {#each resumo.lugares || [] as l (l.fonte)}
      <a class="chip-pessoa" href="#/lugar/{encodeURIComponent(l.fonte)}"><img src={miniatura(l.capa)} alt="" />
        <span><b>📍 {l.nome}</b><small>{numero(l.fotos)} {l.fotos === 1 ? "item" : "itens"}</small></span></a>
    {/each}
    {#each resumo.pessoas || [] as p (p.id)}
      <a class="chip-pessoa" class:ativa={pessoa && pessoa.id === p.id} href="#/pessoa/{p.id}">{#if p.capa}<img src="/api/rostos/{p.capa}/imagem" alt="" />{/if}
        <span><b>{p.nome}</b><small>{numero(p.fotos)} fotos</small></span></a>
    {/each}
  </div>
{/if}
{#if erro}
  <div class="tela-pagina" style="position:absolute;inset:64px 0 0 0">
    <div class="cartao aviso-ia">
      <Icone nome="ia" tamanho={36} />
      <div>
        {#if erro.status === 409}
          <h3>A busca usa a inteligência artificial</h3>
          <p class="meta">{erro.texto}</p>
          <p class="meta">Ela roda no seu PC (nenhuma foto sai do computador) e precisa baixar os modelos uma vez (~1,4 GB).</p>
          <div class="acoes" style="justify-content:flex-start"><button class="btn" onclick={() => ir("ia")}>Abrir Inteligência artificial</button></div>
        {:else}
          <h3>Não deu para buscar</h3><p class="meta">{erro.texto}</p>
        {/if}
      </div>
    </div>
  </div>
{:else if resumo && resumo.sem_ia}
  <p class="meta" style="position:absolute;top:150px;left:20px">{resumo.sem_ia} — sem ela, só o nome das pessoas é procurado.</p>
{:else if resumo}
  {#key fonte + ordemGrade + refinos}
    <Grade {fonte} ordem={ordemGrade} topo={temChips ? 136 : 64} ativa={!app.escolhendo}
           tituloGrupo={parecidasDe ? "Mais parecidas primeiro" : `Mais parecidas com “${q}” primeiro`}
           rotuloGrupo={`${numero(resumo.total)} ${resumo.total === 1 ? "resultado" : "resultados"}`}
           vazioTitulo={parecidasDe ? "Nenhuma foto parecida" : "Nada encontrado"}
           vazioTexto={lendo ? "A IA ainda está lendo as suas fotos: tente de novo daqui a pouco." : "Tente outras palavras (ex.: “praia”, “aniversário”, “cachorro”, “neve”)."} />
  {/key}
{/if}
