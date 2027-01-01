<script>
  // Datas para revisar: fotos cuja data veio só da "data do arquivo" (pode ser a data da cópia, não a do clique).
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, miniatura, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let total = $state(null);
  $effect(() => { app.versaoDados; app.novidades; api("/api/linha/meses?fonte=revisar").then((r) => (total = r.total)).catch(() => {}); });

  // Sugestões pelo nome da pasta ("Natal 2019", "Viagem julho 2017"...).
  let sugestoes = $state([]), abertas = $state(false), ocupado = $state(null);
  $effect(() => { app.versaoDados; api("/api/datas/sugestoes").then((r) => (sugestoes = r)).catch(() => {}); });
  const recarregar = () => api("/api/datas/sugestoes").then((r) => { sugestoes = r; if (!r.length) abertas = false; }).catch(() => {});
  const periodo = (s) => !s.hoje_de ? "" : s.hoje_de === s.hoje_ate ? fmt(s.hoje_de) : `${fmt(s.hoje_de)} a ${fmt(s.hoje_ate)}`;
  const fmt = (d) => d.split("-").reverse().join("/");

  async function aplicar(s) {
    ocupado = s.pasta;
    try {
      const r = await post("/api/datas/sugestoes/aplicar", { pasta: s.pasta });
      avisar(`${numero(r.alteradas)} ${r.alteradas === 1 ? "foto agora é de" : "fotos agora são de"} ${r.texto}`, {
        rotulo: "Desfazer", ms: 9000,
        acao: async () => { await post("/api/midias/data/desfazer", { anteriores: r.anteriores }); dadosMudaram(); recarregar(); },
      });
      dadosMudaram(); await recarregar();
    } catch (e) { avisar(e.message); }
    ocupado = null;
  }
  async function ignorar(s) {
    try { await post("/api/datas/sugestoes/ignorar", { pasta: s.pasta }); await recarregar(); }
    catch (e) { avisar(e.message); }
  }
  function fecharComEsc(e) { if (abertas && e.key === "Escape") { e.stopPropagation(); abertas = false; } }
</script>

<svelte:window onkeydowncapture={fecharComEsc} />

<div class="cab-pagina">
  <button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button>
  <h1>Datas para revisar</h1>
  {#if total != null}<span class="sub">{numero(total)} {total === 1 ? "item" : "itens"}</span>{/if}
  <span class="espaco"></span>
  {#if sugestoes.length}
    <button class="btn" onclick={() => (abertas = true)}><Icone nome="pasta" tamanho={18} />
      {sugestoes.length} {sugestoes.length === 1 ? "sugestão" : "sugestões"} pelo nome da pasta</button>
  {/if}
  <span class="aviso-faixa"><Icone nome="calendario" tamanho={16} /> Selecione e use <b>Corrigir a data</b> na barra de cima
    · uma pasta inteira: <a href="#/pastas">Pastas</a> + Ctrl+A</span>
</div>
<Grade fonte="revisar" topo={64} ativa={!app.escolhendo && !abertas} vazioTitulo="Nenhuma data para revisar"
       vazioTexto="Todas as fotos e vídeos têm uma data confiável (lida de dentro do arquivo ou corrigida por você)." />

{#if abertas}
  <div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) abertas = false; }}>
    <div class="modal" style="width:min(640px,94vw)" role="dialog" aria-modal="true">
      <div class="m-cab"><h3>Datas pelo nome da pasta</h3>
        <div class="caminho">O nome da pasta diz quando as fotos foram tiradas. Aplicar muda o dia no app (a hora de cada foto continua);
          os arquivos no HD não mudam e dá para desfazer.</div></div>
      <div class="lista-sugestoes">
        {#each sugestoes as s (s.pasta)}
          <div class="sugestao-data">
            <div><Icone nome="pasta" tamanho={16} /> <b>{s.nome}</b> <span class="meta">· {s.caminho}</span></div>
            <div class="exemplos">{#each s.exemplos as id}<img src={miniatura(id, "p")} alt="" loading="lazy" />{/each}</div>
            <div class="meta">{numero(s.quantidade)} {s.quantidade === 1 ? "foto" : "fotos"} com data incerta{periodo(s) ? ` (hoje: ${periodo(s)})` : ""}
              → <b style="color:var(--texto)">{s.sugestao.texto}</b>{s.sugestao.precisao === "mes" ? " (o dia fica no começo do mês)" : ""}</div>
            <div class="meta">Por quê: o nome da pasta tem “{s.sugestao.motivo}”</div>
            <div class="acoes">
              <button class="btn" disabled={ocupado === s.pasta} onclick={() => aplicar(s)}><Icone nome="check" tamanho={18} />Usar {s.sugestao.texto}</button>
              <a class="btn sec" href={"#/pastas"} onclick={() => (abertas = false)}>Ver em Pastas</a>
              <button class="btn sec" title="Não sugerir de novo para esta pasta" onclick={() => ignorar(s)}>Não é isso</button>
            </div>
          </div>
        {/each}
      </div>
      <div class="m-rodape"><button class="btn sec" onclick={() => (abertas = false)}>Fechar</button></div>
    </div>
  </div>
{/if}
