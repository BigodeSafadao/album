<script>
  // Unidades e HDs: quantos discos quiser no álbum, cada um entra e sai sem mexer nos outros.
  import { onMount } from "svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, post } from "../lib/api.js";
  import { app, atualizarMotor, avisar, dadosMudaram } from "../lib/estado.svelte.js";
  import { numero, tamanho } from "../lib/util.js";

  let saude = $state(null), unidades = $state(null), erro = $state("");
  const tipos = { interno: "HD interno", removivel: "HD externo / pendrive", rede: "Rede", desconhecido: "Unidade" };
  async function carregar() {
    try { saude = await api("/api/saude"); unidades = await api("/api/unidades"); }
    catch (e) { erro = e.message; }
  }
  onMount(carregar);
  const nomeDe = (u) => `${u.apelido || u.rotulo || "Disco"}${u.conectada && u.letra ? ` (${u.letra}:)` : ""}`;

  function discoInteiro(u) {
    let texto = "O app vai ler o disco inteiro e juntar as fotos e vídeos dele na mesma linha do tempo dos outros HDs. "
      + "Pastas do Windows, de programas e de jogos são puladas. Foto repetida entre HDs aparece uma vez só. Nada é alterado no disco.";
    if (u.bibliotecas) texto += `\n\nAs ${u.bibliotecas} pasta(s) deste disco que já estão no álbum passam a fazer parte do disco inteiro, sem perder nada (favoritos, álbuns e o que já foi lido continuam).`;
    if (u.sistema) texto += "\n\nAtenção: este é o disco do Windows. Ele costuma ter imagens de programas e downloads que não são fotos suas; se preferir, escolha só as pastas em Bibliotecas.";
    app.dialogo = {
      tipo: "confirmar", titulo: `Adicionar ${nomeDe(u)} inteiro ao álbum?`, texto, botao: "Adicionar e analisar",
      aoConfirmar: async () => {
        await post(`/api/unidades/${encodeURIComponent(u.serial)}/disco-inteiro`);
        avisar(`${nomeDe(u)} entrou no álbum. A análise aparece em Bibliotecas.`, { ms: 6000 });
        atualizarMotor(); carregar();
      },
    };
  }

  async function tirarDoAlbum(u) {
    try {
      const p = await post(`/api/unidades/${encodeURIComponent(u.serial)}/tirar-do-album`, { confirmar: false });
      let texto = `Sai do álbum: ${p.pastas.join(", ")}.\n\n`;
      texto += p.somem ? `${numero(p.somem)} foto(s) e vídeo(s) que só estão no álbum por este disco deixam de aparecer (as cópias de backup delas, se houver, continuam guardadas).` : "Nenhuma foto some: todas também estão em outro HD do álbum.";
      if (p.continuam) texto += ` ${numero(p.continuam)} continuam, porque também estão em outro HD.`;
      texto += "\n\nNADA é apagado do disco, e os outros HDs e pastas não mudam. Se você adicionar o disco de novo, favoritos e álbuns voltam.";
      app.dialogo = {
        tipo: "confirmar", titulo: `Tirar ${nomeDe(u)} do álbum?`, texto, botao: "Tirar do álbum", perigo: true,
        aoConfirmar: async () => {
          await post(`/api/unidades/${encodeURIComponent(u.serial)}/tirar-do-album`, { confirmar: true });
          avisar(`${nomeDe(u)} saiu do álbum`); dadosMudaram(); app.novidades++; carregar();
        },
      };
    } catch (e) { avisar(e.message); }
  }
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <h1>Unidades e HDs</h1>
  <p class="sub">Coloque quantos HDs quiser no álbum: o app analisa um de cada vez e junta tudo numa linha do tempo só.
    Depois, cada disco pode sair do álbum sem mexer nos outros. Cada HD é reconhecido pelo número de série, não pela letra.</p>
  {#if erro}<p class="erro">Não consegui falar com o motor do app: {erro}</p>{/if}
  <div class="cartoes">
    {#if !unidades}<div class="meta">Procurando unidades…</div>{/if}
    {#each unidades || [] as u (u.serial)}
      {@const usado = u.tamanho_total && u.livre != null ? (1 - u.livre / u.tamanho_total) * 100 : null}
      <div class="cartao">
        <h3><Icone nome="hd" tamanho={18} />{nomeDe(u)}
          <span class="etiq {u.conectada ? 'ok' : 'off'}">{u.conectada ? "conectado" : "desconectado"}</span></h3>
        <div class="meta">{tipos[u.tipo] || "Unidade"}{u.sistema_arquivos ? " · " + u.sistema_arquivos : ""}{u.sistema ? " · disco do Windows" : ""}</div>
        {#if usado != null}<div class="progresso"><div style="width:{usado.toFixed(0)}%"></div></div>{/if}
        <div class="meta">{u.livre != null ? tamanho(u.livre) + " livres de " : ""}{tamanho(u.tamanho_total)}
          {#if !u.conectada && u.ultima_letra}<br />Última vez visto como {u.ultima_letra}:{/if}</div>

        <div class="papel-disco">
          {#if u.disco_inteiro}<span class="etiq ok">No álbum: disco inteiro</span>
          {:else if u.bibliotecas}<span class="etiq ok">No álbum: {u.bibliotecas} pasta{u.bibliotecas > 1 ? "s" : ""}</span>
          {:else}<span class="etiq off">Fora do álbum</span>{/if}
          {#if u.e_destino_backup}<span class="etiq backup">Disco de backup · {numero(u.copias_backup)} cópias</span>{/if}
        </div>
        {#if u.fotos}<div class="meta">{numero(u.fotos)} fotos e vídeos no álbum por este disco · {numero(u.so_aqui)} não estão em nenhum outro disco do álbum</div>{/if}

        <div class="acoes">
          {#if u.conectada && !u.disco_inteiro}
            <button class="btn" onclick={() => discoInteiro(u)}>{u.bibliotecas ? "Usar o disco inteiro" : "Adicionar o disco inteiro"}</button>
          {/if}
          {#if u.conectada && !u.bibliotecas}<a class="btn sec" href="#/bibliotecas">Escolher pastas</a>{/if}
          {#if u.bibliotecas}<button class="btn sec perigo" onclick={() => tirarDoAlbum(u)}>Tirar do álbum</button>{/if}
        </div>
      </div>
    {/each}
  </div>
  <p class="meta" style="margin-top:18px">Serial dos discos e detalhes técnicos ficam no quadro abaixo.</p>
  {#if saude}
    <div class="cartao" style="margin-top:8px"><div class="meta"><b style="color:var(--texto)">Sistema</b><br />
      Banco de dados: versão {saude.versao_banco}<br />ExifTool: {saude.exiftool || "não encontrado"}<br />
      FFmpeg: {saude.ffmpeg || "não encontrado"}<br />Pasta de dados do app: {saude.pasta_dados}<br />
      Pasta de miniaturas: {saude.pasta_miniaturas}<br />
      {#each unidades || [] as u}{nomeDe(u)}: número de série {u.serial}<br />{/each}</div></div>
  {/if}
</div>
