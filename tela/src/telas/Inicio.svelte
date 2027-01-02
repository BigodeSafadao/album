<script>
  // Início: o app recebe você. Lembrança do dia, histórias, datas chegando e fotos recentes. Só mostra o que não é íntimo.
  import { onDestroy } from "svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, miniatura, patch } from "../lib/api.js";
  import { app, avisar, ir } from "../lib/estado.svelte.js";
  import { criarLista } from "../lib/lista.js";
  import { numero, Prefs } from "../lib/util.js";

  let d = $state(null), agora = $state(new Date()), timer, editando = $state(false), nome = $state("");
  const dia = (x) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
  const hoje = $derived(dia(agora));
  async function carregar() {
    clearTimeout(timer);
    try { d = await api(`/api/inicio?hoje=${hoje}`); } catch (e) { avisar(e.message); }
    if (!d || d.privacidade === "preparando") timer = setTimeout(carregar, 5000);
  }
  $effect(() => { app.versaoDados; hoje; carregar(); });
  const relogio = setInterval(() => (agora = new Date()), 30000);      // virou a tarde, virou o dia: a tela acompanha
  onDestroy(() => { clearInterval(relogio); clearTimeout(timer); });

  let arrumar = $state(0);
  api("/api/arrumar?n=0").then((r) => (arrumar = r.total)).catch(() => {});

  const hora = $derived(agora.getHours());
  const parte = $derived(hora >= 5 && hora < 12 ? "manha" : hora >= 12 && hora < 18 ? "tarde" : "noite");
  const SAUDACAO = { manha: "Bom dia", tarde: "Boa tarde", noite: "Boa noite" };
  const porExtenso = $derived(agora.toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" }));
  const data = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("pt-BR", { day: "numeric", month: "long", year: "numeric" });
  const haAnos = (n) => (n === 1 ? "um ano" : `${n} anos`);
  const frase = $derived.by(() => {
    if (!d) return "";
    const perto = d.datas[0];
    if (perto && perto.faltam === 0) return `Hoje é dia de festa: ${perto.titulo}.`;
    const l = d.lembranca;
    if (l && l.mesmo_dia && l.anos > 0) return `Há ${haAnos(l.anos)}, neste mesmo dia, você guardou esta lembrança.`;
    if (l && l.anos > 0) return `Separei uma lembrança de ${haAnos(l.anos)} atrás para você.`;
    return "Suas lembranças, do seu jeito.";
  });
  const faltam = (n) => (n === 0 ? "É hoje!" : n === 1 ? "É amanhã" : `Faltam ${n} dias`);

  let vistas = $state(Prefs.ler("historias.vistas", {}));
  const viu = (h) => vistas.dia === hoje && (vistas.chaves || []).includes(h.chave);
  $effect(() => { if (!app.apresentacao) vistas = Prefs.ler("historias.vistas", {}); });
  const abrirHistoria = (i) => { app.apresentacao = { historias: d.historias, atual: i, dia: hoje, chave: "historias", titulo: "", itens: [] }; };
  const abrirFoto = (ids, i) => { app.visor = { grade: Object.assign(criarLista(ids.map((id) => [id, null, 0, 0, 0, null, null, 0])), { sequencia: false }), chave: "lista", i }; };

  async function salvarNome() {
    editando = false;
    if (nome.trim() === d.nome) return;
    try { d.nome = (await patch("/api/inicio", { nome })).nome; } catch (e) { avisar(e.message); }
  }
  const focar = (el) => { el.focus(); el.select(); };
  const vazio = $derived(d && d.privacidade !== "preparando" && !d.lembranca && !d.historias.length);
</script>

<div class="tela-pagina inicio {parte}" style="position:absolute;inset:0">
  <header>
    <p class="data">{porExtenso}</p>
    {#if d}
      <h1>{SAUDACAO[parte]}{#if editando}, <input class="nome" bind:value={nome} maxlength="40" aria-label="Seu nome" use:focar onblur={salvarNome}
            onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") { nome = d.nome; editando = false; } }} />
        {:else if d.nome}, <button class="nome" title="Mudar o nome" onclick={() => { nome = d.nome; editando = true; }}>{d.nome}</button>{/if}</h1>
      {#if !d.nome && !editando}<button class="link-sutil" onclick={() => { nome = ""; editando = true; }}>Como quer ser chamado?</button>{/if}
      <p class="frase">{frase}</p>
    {/if}
  </header>

  {#if d && d.privacidade === "preparando"}
    <div class="preparando"><span class="giro"></span><div><b>Arrumando o seu Início</b>
      <div class="meta">A IA está separando as fotos íntimas, para nada aparecer aqui de surpresa. Leva um minuto ou dois.</div></div></div>
  {:else if vazio}
    <div class="preparando"><Icone nome="fotos" tamanho={40} /><div><b>Aqui vão morar as suas lembranças</b>
      <div class="meta">Assim que o app ler as suas fotos, elas aparecem. Comece em <a href="#/bibliotecas">Meus HDs</a>.</div></div></div>
  {:else if d}
    {#if d.historias.length}
      <section class="bloco" style="--ordem:1" aria-label="Histórias">
        <h2>Histórias</h2>
        <div class="historias">
          {#each d.historias as h, i (h.chave)}
            <button class="historia" class:vista={viu(h)} style="--i:{i}" onclick={() => abrirHistoria(i)}>
              <span class="foto" style="background-image:url({miniatura(h.capa_id, 'p')})"></span>
              <span class="legenda"><b>{h.titulo}</b><small>{h.subtitulo}</small></span>
            </button>
          {/each}
        </div>
      </section>
    {/if}

    <div class="colunas">
      {#if d.lembranca}
        {@const l = d.lembranca}
        <section class="bloco" style="--ordem:2">
          <h2>Lembrança do dia</h2>
          <button class="lembranca-dia" onclick={() => abrirFoto([l.id], 0)} aria-label="Abrir a lembrança do dia">
            <img class="fundo" src={miniatura(l.id)} alt="" aria-hidden="true" />
            <img class="principal" src={miniatura(l.id, "p")} alt="" />
            <span class="legenda"><b>{l.anos > 0 ? `Há ${haAnos(l.anos)}` : "Este ano"}</b><small>{data(l.data)}{l.cidade ? ` · ${l.cidade}` : ""}</small></span>
          </button>
        </section>
      {/if}
      <div class="lado">
        <section class="bloco" style="--ordem:3">
          <h2>Datas chegando</h2>
          <div class="cartao datas">
            {#each d.datas.slice(0, 4) as x (x.id)}
              <div class="linha-data" class:hoje={x.faltam === 0}><span class="bola"><Icone nome={x.tipo === "aniversario" ? "bolo" : x.tipo === "casamento" ? "estrelaCheia" : "calendario"} tamanho={22} /></span>
                <div><b>{x.titulo}</b><small>{faltam(x.faltam)}</small></div></div>
            {:else}
              <p class="meta">{d.tem_datas ? "Nada nas próximas semanas." : "Cadastre os aniversários de quem você gosta. Eu lembro você e separo as fotos do dia."}</p>
            {/each}
            <button class="btn sec" onclick={() => { app.abrirDatas = true; ir("momentos"); }}>{d.tem_datas ? "Ver as datas" : "Cadastrar uma data"}</button>
          </div>
        </section>
        {#if d.recentes.length}
          <section class="bloco" style="--ordem:4">
            <h2>Dos últimos dias</h2>
            <div class="recentes">
              {#each d.recentes.slice(0, 8) as id, i (id)}<button onclick={() => abrirFoto(d.recentes, i)} aria-label="Abrir foto"><img src={miniatura(id)} alt="" loading="lazy" />{#if i === 7 && d.recentes.length > 8}<span>+{numero(d.recentes.length - 8)}</span>{/if}</button>{/each}
            </div>
          </section>
        {/if}
      </div>
    </div>
    {#if arrumar >= 5}
      <a class="arrumar-inicio" href="#/arrumar"><Icone nome="ia" tamanho={24} /><span><b>Arrumação de 5 minutos</b><small>Umas 20 perguntas rápidas: quem é, qual foto fica, é ou não é.</small></span><Icone nome="proxima" /></a>
    {/if}
    {#if d.privacidade === "sem_ia"}<p class="meta">Com a <a href="#/ia">inteligência artificial</a> ligada, as fotos íntimas ficam de fora desta tela.</p>{/if}
  {/if}
</div>

<style>
  .arrumar-inicio { display: flex; align-items: center; gap: 16px; margin: 30px 0 10px; padding: 16px 20px; border-radius: 20px; background: var(--painel); border: 1px solid var(--borda); color: var(--texto); text-decoration: none; max-width: 640px; transition: background .2s; }
  .arrumar-inicio:hover { background: var(--hover); } .arrumar-inicio span { flex: 1; display: grid; gap: 3px; } .arrumar-inicio b { font-weight: 500; } .arrumar-inicio small { color: var(--suave); font-size: 13.5px; }
  .inicio { padding-top: 34px; --luz: #fbbc04; }
  .inicio::before { content: ""; position: absolute; top: -260px; left: -80px; width: 760px; height: 520px; border-radius: 50%; background: var(--luz); opacity: .13; filter: blur(90px); pointer-events: none; }
  .tarde { --luz: #f2784b; } .noite { --luz: #5b6ee1; }
  header { position: relative; margin-bottom: 34px; }
  .data { margin: 0 0 6px; color: var(--suave); font-size: 15px; }
  .data::first-letter { text-transform: uppercase; }
  h1 { font-size: clamp(34px, 4.4vw, 52px); font-weight: 400; margin: 0; line-height: 1.12; letter-spacing: -.01em; }
  .nome { font: inherit; letter-spacing: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; }
  input.nome { width: 9em; border-bottom: 2px solid var(--destaque); outline: none; cursor: text; }
  .frase { margin: 10px 0 0; font-size: 17px; color: var(--suave); max-width: 52ch; line-height: 1.45; }
  h2 { margin: 0 0 14px; font-size: 17px; font-weight: 500; }
  .bloco { position: relative; animation: chegar .55s cubic-bezier(.22,.8,.24,1) backwards; animation-delay: calc(var(--ordem) * 70ms); }
  @keyframes chegar { from { opacity: 0; transform: translateY(18px); } }
  .historias { display: flex; gap: 14px; overflow-x: auto; padding: 4px 6px 14px; margin: 0 -6px 26px; scroll-snap-type: x proximity; }
  .historia { position: relative; flex: none; width: 168px; height: 250px; border: 0; padding: 0; border-radius: 20px; overflow: hidden; cursor: pointer; scroll-snap-align: start; color: #fff; text-align: left;
    background: var(--placeholder); box-shadow: 0 0 0 2px var(--fundo), 0 0 0 4px var(--destaque); margin: 2px; transition: transform .3s cubic-bezier(.22,.8,.24,1), box-shadow .3s; }
  .historia.vista { box-shadow: 0 0 0 2px var(--fundo), 0 0 0 3px var(--borda); }
  .historia:hover { transform: translateY(-5px); }
  .historia .foto { position: absolute; inset: 0; background: center/cover; transition: transform 1.2s cubic-bezier(.22,.8,.24,1); }
  .historia:hover .foto { transform: scale(1.08); }
  .legenda { position: absolute; left: 0; right: 0; bottom: 0; padding: 56px 16px 15px; background: linear-gradient(transparent, rgba(0,0,0,.78)); display: flex; flex-direction: column; gap: 3px; color: #fff; text-align: left; }
  .legenda b { font-size: 17px; font-weight: 600; line-height: 1.2; } .legenda small { font-size: 13px; opacity: .88; }
  .colunas { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(270px, 1fr); gap: 32px; align-items: start; }
  .lembranca-dia { position: relative; display: block; width: 100%; aspect-ratio: 16 / 10.5; border: 0; padding: 0; border-radius: 26px; overflow: hidden; cursor: pointer; background: #000; }
  .fundo { position: absolute; inset: -30px; width: calc(100% + 60px); height: calc(100% + 60px); object-fit: cover; filter: blur(28px) brightness(.55); }
  .principal { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; animation: respirar-foto 26s ease-in-out infinite alternate; }
  @keyframes respirar-foto { to { transform: scale(1.06); } }
  .lembranca-dia .legenda { padding: 70px 24px 20px; } .lembranca-dia .legenda b { font-size: 24px; font-weight: 500; } .lembranca-dia .legenda small { font-size: 15px; }
  .lado { display: flex; flex-direction: column; gap: 30px; }
  .datas { border-radius: 20px; display: flex; flex-direction: column; gap: 14px; align-items: flex-start; } .datas .meta { margin: 0; font-size: 14px; line-height: 1.5; }
  .linha-data { display: flex; gap: 14px; align-items: center; } .linha-data b { font-weight: 500; font-size: 15px; } .linha-data small { display: block; color: var(--suave); font-size: 13px; margin-top: 2px; }
  .bola { width: 42px; height: 42px; border-radius: 50%; display: grid; place-items: center; background: var(--painel2); color: var(--destaque); flex: none; }
  .hoje .bola { background: var(--destaque); color: var(--fundo); } .hoje small { color: var(--destaque); font-weight: 600; }
  .recentes { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
  .recentes button { position: relative; border: 0; padding: 0; aspect-ratio: 1; border-radius: 12px; overflow: hidden; cursor: pointer; background: var(--placeholder); }
  .recentes img { width: 100%; height: 100%; object-fit: cover; display: block; transition: transform .4s; } .recentes button:hover img { transform: scale(1.08); }
  .recentes span { position: absolute; inset: 0; display: grid; place-items: center; background: rgba(0,0,0,.55); color: #fff; font-size: 17px; font-weight: 600; }
  .preparando { position: relative; display: flex; gap: 20px; align-items: center; padding: 30px; border-radius: 22px; background: var(--painel); border: 1px solid var(--borda); max-width: 640px; }
  .preparando > :global(.ic-svg) { color: var(--destaque); flex: none; } .preparando b { font-size: 17px; font-weight: 500; } .preparando .meta { margin-top: 5px; font-size: 14px; line-height: 1.5; }
  @media (max-width: 1050px) { .colunas { grid-template-columns: 1fr; } }
  :global([data-animacao="menos"]) .bloco, :global([data-animacao="menos"]) .principal { animation: none; }
  @media (prefers-reduced-motion: reduce) { .bloco, .principal { animation: none; } }
</style>
