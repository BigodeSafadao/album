<script>
  // Limpeza e cache: tira do app o que não está mais em pasta nenhuma. Nada no HD é apagado.
  import Icone from "../componentes/Icone.svelte";
  import { api, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { limparPrevia, tamanhoPrevia } from "../lib/cache.js";
  import { numero, tamanho } from "../lib/util.js";

  let cache = $state(null), previaTela = $state(0), limpandoCache = $state(false);
  let refazerMini = $state(false), apagarVideos = $state(false), ocupadoCache = $state(false);
  $effect(() => { app.versaoDados; api("/api/cache").then((r) => (cache = r)).catch(() => {}); tamanhoPrevia().then((n) => (previaTela = n)); });
  async function limparCache() {
    ocupadoCache = true;
    try {
      const r = await post("/api/cache/limpar", { refazer_miniaturas: refazerMini, apagar_videos: apagarVideos });
      await limparPrevia();
      limpandoCache = false;
      avisar(`Cache limpo: ${tamanho(r.bytes)} liberados` + (r.refazer_miniaturas ? ` · refazendo ${numero(r.refazer_miniaturas)} miniaturas aos poucos` : ""), { ms: 7000 });
      dadosMudaram();
    } catch (e) { avisar(e.message); }
    ocupadoCache = false;
  }

  let r = $state(null);
  let incluir = $state({ orfas: false, sumidas: false });
  async function carregar() { try { r = await api("/api/limpeza/resumo"); } catch (e) { avisar(e.message); } }
  $effect(() => { app.versaoDados; carregar(); });

  async function limpar(qual) {
    try {
      const corpo = { incluir_suas: qual !== "cache" && incluir[qual] };
      const plano = await post(`/api/limpeza/${qual}`, corpo);
      const n = qual === "cache" ? plano.arquivos : plano.midias;
      if (!n) { avisar("Nada para limpar."); return; }
      const texto = qual === "cache"
        ? `${numero(plano.arquivos)} arquivos de miniatura/prévia (${tamanho(plano.bytes)}) de fotos que não estão mais no app serão apagados da pasta do app. As suas fotos não são tocadas.`
        : `${numero(plano.midias)} item(ns) saem do app${corpo.incluir_suas ? ", incluindo os que têm favorito, álbum, descrição ou marcador (isso se perde)" : ""}.\n\nNada é apagado do HD: se a pasta voltar a ser adicionada, as fotos aparecem de novo${corpo.incluir_suas ? " (sem o que você tinha organizado)" : ""}.`;
      app.dialogo = {
        tipo: "confirmar", titulo: "Limpar?", texto, botao: "Limpar", perigo: !!corpo.incluir_suas,
        aoConfirmar: async () => {
          await post(`/api/limpeza/${qual}`, { ...corpo, confirmar: true });
          avisar("Limpeza feita"); dadosMudaram(); carregar();
        },
      };
    } catch (e) { avisar(e.message); }
  }
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div style="display:flex;align-items:center;gap:8px">
    <button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button>
    <h1 style="margin:0">Limpeza e cache</h1>
  </div>
  <p class="sub" style="margin-top:8px">Só mexe no app. <b>Nenhum arquivo dos seus HDs é apagado aqui.</b></p>
  {#if r}
    <div class="cartoes">
      <div class="cartao">
        <h3>Fotos de pastas que você tirou do app</h3>
        <div class="meta">Quando você remove uma pasta em Meus HDs, o app guarda as fotos dela (com álbuns e favoritos) caso ela volte.</div>
        <div class="numero-limpeza">{numero(r.orfas.midias)}</div>
        {#if r.orfas.com_coisas_suas}<div class="meta">{numero(r.orfas.com_coisas_suas)} têm algo seu (favorito, álbum, descrição, marcador ou data corrigida) e ficam guardadas, a não ser que você marque abaixo.</div>{/if}
        <label class="marcar-opcao"><input type="checkbox" bind:checked={incluir.orfas} /> Tirar também as que têm algo seu</label>
        <div class="acoes"><button class="btn sec" disabled={!r.orfas.midias} onclick={() => limpar("orfas")}>Tirar do app</button></div>
      </div>
      <div class="cartao">
        <h3>Arquivos que sumiram do HD</h3>
        <div class="meta">O HD estava ligado e o arquivo não estava mais lá (apagado ou movido para fora das bibliotecas).</div>
        <div class="numero-limpeza">{numero(r.sumidas.midias)}</div>
        {#if r.sumidas.com_coisas_suas}<div class="meta">{numero(r.sumidas.com_coisas_suas)} têm algo seu e ficam guardadas, a não ser que você marque abaixo.</div>{/if}
        <label class="marcar-opcao"><input type="checkbox" bind:checked={incluir.sumidas} /> Tirar também as que têm algo seu</label>
        <div class="acoes"><button class="btn sec" disabled={!r.sumidas.midias} onclick={() => limpar("sumidas")}>Tirar do app</button></div>
      </div>
      <div class="cartao">
        <h3>Miniaturas que sobraram</h3>
        <div class="meta">Miniaturas, prévias e legendas de fotos que não estão mais no app. Ficam na pasta do app no disco do Windows.</div>
        <div class="numero-limpeza">{tamanho(r.cache.bytes_sobras)}</div>
        <div class="meta">{numero(r.cache.sobras)} arquivos · todas as miniaturas juntas ocupam {tamanho(r.cache.bytes)}</div>
        <div class="acoes"><button class="btn sec" disabled={!r.cache.sobras} onclick={() => limpar("cache")}>Apagar o que sobrou</button></div>
      </div>
      <div class="cartao">
        <h3>Cache do app</h3>
        <div class="meta">O que o app guarda para abrir rápido. Limpe se ele estiver travando ou mostrando miniaturas erradas.</div>
        <div class="numero-limpeza">{cache ? tamanho(cache.bytes + previaTela) : "…"}</div>
        {#if cache}<div class="meta">Miniaturas e prévias {tamanho(cache.partes.miniaturas + cache.partes.previas)}{#if cache.partes.videos} · vídeos convertidos {tamanho(cache.partes.videos)}{/if}{#if cache.partes.rostos} · rostos {tamanho(cache.partes.rostos)}{/if}{#if cache.memoria.arquivos} · memória de {numero(cache.memoria.arquivos)} arquivos fora do álbum{/if}</div>{/if}
        <div class="acoes"><button class="btn sec" onclick={() => { refazerMini = false; apagarVideos = false; limpandoCache = true; }}>Limpar o cache</button></div>
      </div>
    </div>
  {/if}
</div>

{#if limpandoCache}
  <div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget && !ocupadoCache) limpandoCache = false; }}>
    <div class="modal" style="width:min(560px,94vw)" role="dialog" aria-modal="true">
      <div class="m-cab"><h3>Limpar o cache</h3>
        <div class="caminho" style="word-break:normal">Use se o app estiver travando ou mostrando miniaturas erradas. Nenhuma foto, álbum, nome ou
          leitura da IA é apagado — só o que o app consegue refazer sozinho.</div></div>
      <div style="padding:4px 24px 8px;display:grid;gap:12px">
        <div class="meta">Sempre: miniaturas que sobraram, recortes de rostos, a prévia da tela e o que o navegador do app guardou.</div>
        <label class="linha-ia"><input type="checkbox" bind:checked={refazerMini} />
          <div>Refazer as miniaturas e prévias<div class="meta">Das fotos dos HDs ligados agora (o app refaz aos poucos, em segundo plano).
            As dos HDs desligados ficam, senão essas fotos ficariam sem imagem.</div></div></label>
        <label class="linha-ia"><input type="checkbox" bind:checked={apagarVideos} />
          <div>Apagar também os vídeos convertidos<div class="meta">Refazer pode levar horas. Só se algum vídeo estiver com problema.</div></div></label>
      </div>
      <div class="m-rodape">
        <button class="btn sec" disabled={ocupadoCache} onclick={() => (limpandoCache = false)}>Cancelar</button>
        <button class="btn perigo" disabled={ocupadoCache} onclick={limparCache}>{ocupadoCache ? "Limpando…" : "Limpar"}</button>
      </div>
    </div>
  </div>
{/if}
