<script>
  // Ferramentas → Desempenho: quanto do PC o app usa, e o teste de 2 minutos.
  import { onDestroy } from "svelte";
  import Icone from "../componentes/Icone.svelte";
  import { apagar, api, patch, post } from "../lib/api.js";
  import { avisar, ir } from "../lib/estado.svelte.js";
  import { numero, Prefs } from "../lib/util.js";
  import { aplicarAnimacao } from "../lib/voo.js";
  let menos = $state(Prefs.ler("animacao.menos", false));

  let s = $state(null), f = $state(0), timer, quadro, antes = 0, alvo = 0, total = 120, rodava = false;
  const t = $derived(s?.teste?.rodando ? s.teste : null);
  const r = $derived(s?.resultado);

  function receber(n) {
    if (n.teste?.rodando) {
      if (!rodava) f = n.teste.fracao;
      alvo = n.teste.fracao; total = n.teste.total || 120;
      rodava = true;
    } else if (rodava) {
      rodava = false;
      if (n.teste?.erro) avisar(n.teste.erro, { ms: 7000 });
      else if (!n.teste?.cancelado) avisar("Teste pronto. O app já está usando o melhor ajuste para este PC.", { ms: 6000 });
    }
    s = n;
  }
  async function ler() {
    try { receber(await api("/api/desempenho")); } catch (e) {}
    clearTimeout(timer);
    timer = setTimeout(ler, s?.teste?.rodando ? 500 : 3000);
  }
  ler();
  // O desenho anda no ritmo do relógio; o que vem do app só corrige o rumo. Por isso não dá trancos.
  function andar(agora) {
    const d = Math.min(0.1, (agora - antes) / 1000); antes = agora;
    if (rodava) { alvo = alvo > 0 ? Math.min(0.995, alvo + d / total) : 0; f += (alvo - f) * Math.min(1, d * 4); }
    quadro = requestAnimationFrame(andar);
  }
  quadro = requestAnimationFrame(andar);
  onDestroy(() => { clearTimeout(timer); cancelAnimationFrame(quadro); });

  // v0.19.0: cada IA na placa de vídeo.
  let placa = $state(null), relogioPlaca;
  async function lerPlaca() {
    try { placa = await api("/api/ia/placa"); } catch (e) {}
    clearTimeout(relogioPlaca);
    if (placa?.medindo) relogioPlaca = setTimeout(lerPlaca, 2500);
  }
  lerPlaca();
  onDestroy(() => clearTimeout(relogioPlaca));
  async function ligarPlaca(sim) { if (placa.ligada === sim) return;
    try {
      await patch("/api/ia", { placa: sim }); await lerPlaca();
      avisar(sim ? "Placa de vídeo ligada nas IAs" : "Placa de vídeo desligada: as IAs ficam mais lentas", { ms: 9000, rotulo: "Desfazer", acao: () => ligarPlaca(!sim) });
    } catch (e) { avisar(e.message); lerPlaca(); } }
  async function medirPlaca() { try { placa = await post("/api/ia/placa/medir"); lerPlaca(); } catch (e) { avisar(e.message); } }
  const vezes = (v) => v.toLocaleString("pt-BR", { maximumFractionDigits: 1 });

  async function agir(p) { try { receber(await p); ler(); } catch (e) { avisar(e.message, { ms: 6000 }); } }
  const mudar = (modo) => agir(patch("/api/desempenho", { modo }));

  const restam = $derived(Math.max(0, Math.ceil(total * (1 - f))));
  const relogio = $derived(`${Math.floor(restam / 60)}:${String(restam % 60).padStart(2, "0")}`);
  const VOLTA = 2 * Math.PI * 130;
  const pct = (m) => Math.round((s.fios_por_modo[m] / s.nucleos) * 100);
  const MODOS = [
    { id: "auto", ic: "ia", nome: "Automático", texto: () => "Leve enquanto você usa o PC. Força total quando ele fica 3 minutos parado." },
    { id: "leve", ic: "raio", nome: "Leve", texto: () => `Uma IA de cada vez, com até ${pct("leve")}% do processador.` },
    { id: "medio", ic: "raio", nome: "Médio", texto: () => `Uma IA de cada vez, com até ${pct("medio")}% do processador.` },
    { id: "forca", ic: "raio", nome: "Força total", texto: () => r ? `O máximo que rende neste PC${r.juntas > 1 ? `, com ${r.juntas} IAs juntas` : ""}.`
      : "Usa tudo o que o PC tem." },
  ];
  const AGORA = { pausa: "Parado", leve: "Leve", medio: "Médio", forca: "Força total" };

  // A linha viva da velocidade, com curvas.
  const linha = $derived.by(() => {
    const v = t?.velocidade || [];
    if (v.length < 2) return null;
    const teto = Math.max(...v) * 1.15 || 1, pts = v.map((y, i) => [(i / (v.length - 1)) * 600, 78 - (y / teto) * 70]);
    let d = `M${pts[0][0]},${pts[0][1]}`;
    for (let i = 1; i < pts.length; i++) { const [a, b] = pts[i - 1], [x, y] = pts[i], m = (a + x) / 2; d += `C${m},${b} ${m},${y} ${x},${y}`; }
    return { d, area: `${d}L600,80L0,80Z` };
  });
  const juntas = $derived(r ? [1, 2, 3].map((n) => ({ n, v: r.por_juntas[n] })) : []);
  const maior = $derived(Math.max(...juntas.map((j) => j.v), 0.0001));
  const ganho = (v) => Math.round((v / r.por_juntas[1] - 1) * 100);
  const gb = (b) => `${numero(Math.round(b / 1024 ** 3))} GB`;
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div style="display:flex;align-items:center;gap:8px">
    <button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button>
    <h1 style="margin:0">Desempenho</h1>
  </div>
  <p class="sub" style="margin-top:8px">Quanto do seu PC o app pode usar para trabalhar nas fotos.</p>

  {#if s}
    <div class="modos" role="radiogroup" aria-label="Modo de desempenho">
      {#each MODOS as m (m.id)}
        <button class="modo" class:ativo={s.modo === m.id} role="radio" aria-checked={s.modo === m.id} onclick={() => mudar(m.id)}>
          <span class="barras" aria-hidden="true">{#each [1, 2, 3] as b}<i class:cheia={m.id === "auto" || b <= { leve: 1, medio: 2, forca: 3 }[m.id]} class:viva={m.id === "auto"}></i>{/each}</span>
          <b>{m.nome}</b><small>{m.texto()}</small>
        </button>
      {/each}
    </div>
    <p class="meta agora"><i class="ponto {s.nivel}"></i><span>Agora: <b>{AGORA[s.nivel]}</b>, {s.motivo}. Outros programas usam {s.outros}% do processador.</span></p>
    <div class="jogo" class:ligado={s.continuar}>
      <span class="ic-jogo"><Icone nome="jogo" tamanho={28} /></span>
      <div class="jogo-texto"><b>Com um jogo ou programa pesado aberto</b>
        <small>{s.continuar ? "O app continua, no modo escolhido acima. O jogo tem a preferência, mas pode perder desempenho." : "O app para e volta sozinho quando o PC ficar livre."}</small></div>
      <div class="escolha" role="radiogroup" aria-label="Com jogo aberto">
        <button role="radio" aria-checked={!s.continuar} class:ativa={!s.continuar} onclick={() => agir(patch("/api/desempenho", { continuar: false }))}>Parar</button>
        <button role="radio" aria-checked={s.continuar} class:ativa={s.continuar} onclick={() => agir(patch("/api/desempenho", { continuar: true }))}>Continuar</button>
      </div>
    </div>
    <p class="meta" style="margin:10px 0 0">Também dá para trocar pela barra de cima ou pelo ícone perto do relógio (botão direito). A varinha sempre tem prioridade.</p>

    {#if placa?.existe}
      <section class="placa-ia">
        <div class="placa-topo">
          <div class="jogo-texto"><b>Placa de vídeo nas IAs</b>
            <small>{placa.placas.join(", ")}. O app testa cada IA e usa a placa só onde ela é mais rápida e dá a mesma resposta.</small></div>
          <div class="escolha" role="radiogroup" aria-label="Usar a placa de vídeo nas IAs">
            <button role="radio" aria-checked={!placa.ligada} class:ativa={!placa.ligada} onclick={() => ligarPlaca(false)}>Não usar</button>
            <button role="radio" aria-checked={placa.ligada} class:ativa={placa.ligada} onclick={() => ligarPlaca(true)}>Usar</button>
          </div>
        </div>
        {#if placa.ligada}
          <ul class="ias">
            {#each placa.ias as x (x.nome)}
              <li class:vale={x.vale}><span>{x.nome}</span>
                <b>{!x.medida ? (placa.medindo ? "testando…" : "a testar") : x.vale ? `${vezes(x.vezes)}x mais rápida na placa` : `no processador: ${x.motivo}`}</b></li>
            {/each}
          </ul>
          <div class="placa-pe"><button class="btn sec" disabled={placa.medindo} onclick={medirPlaca}><Icone nome="recomecar" tamanho={18} />{placa.medindo ? "Testando…" : "Testar de novo"}</button>
            <span class="meta">{placa.medindo && !placa.livre ? "O teste começa quando o jogo fechar, ou se você escolher Continuar ali em cima." : "Com um jogo em tela cheia, as IAs voltam para o processador."}</span></div>
        {/if}
      </section>
    {/if}

    <label class="linha-ia" style="margin-top:14px"><input type="checkbox" bind:checked={menos} onchange={() => { Prefs.gravar("animacao.menos", menos); aplicarAnimacao(); }} />
      <div>Menos animações nas telas</div></label>

    <div class="palco" class:rodando={!!t}>
      {#if t}
        <div class="medidor">
          <svg viewBox="0 0 300 300" role="progressbar" aria-label="Andamento do teste" aria-valuemin="0" aria-valuemax="100" aria-valuenow={Math.round(f * 100)}>
            <defs>
              <linearGradient id="ag" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8ab4f8" /><stop offset=".5" stop-color="#c58af9" /><stop offset="1" stop-color="#78d9ec" /></linearGradient>
              <linearGradient id="liq" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8ab4f8" /><stop offset="1" stop-color="#5b3fd6" /></linearGradient>
              <clipPath id="bola"><circle cx="150" cy="150" r="114" /></clipPath>
            </defs>
            <circle class="trilho" cx="150" cy="150" r="130" />
            <circle class="arco" cx="150" cy="150" r="130" stroke="url(#ag)" stroke-dasharray={VOLTA} stroke-dashoffset={VOLTA * (1 - f)} />
            <g clip-path="url(#bola)">
              <circle class="vidro" cx="150" cy="150" r="114" />
              <g style="transform:translateY({268 - f * 240}px)">
                <path class="onda tras" d="M0,0 Q37.5,-14 75,0 T150,0 T225,0 T300,0 T375,0 T450,0 T525,0 T600,0 V300 H0 Z" fill="url(#liq)" />
                <path class="onda" d="M0,0 Q37.5,-10 75,0 T150,0 T225,0 T300,0 T375,0 T450,0 T525,0 T600,0 V300 H0 Z" fill="url(#liq)" />
              </g>
            </g>
          </svg>
          <div class="centro"><b>{alvo > 0 ? relogio : "…"}</b><span>{alvo > 0 ? "restam" : "liberando o PC"}</span></div>
        </div>
        <div class="lado">
          {#key t.etapa}<h2 class="entrada">{t.etapas[t.etapa]}</h2>{/key}
          <ol class="etapas">
            {#each t.etapas as e, i}<li class:feita={i < t.etapa} class:atual={i === t.etapa}><i>{#if i < t.etapa}<Icone nome="check" tamanho={14} />{/if}</i>{e}</li>{/each}
          </ol>
          <svg class="viva" viewBox="0 0 600 80" preserveAspectRatio="none" aria-hidden="true">
            {#if linha}<path d={linha.area} fill="url(#liq)" opacity=".25" /><path d={linha.d} fill="none" stroke="url(#ag)" stroke-width="2.5" vector-effect="non-scaling-stroke" />{/if}
          </svg>
          <p class="meta" style="margin:0">Para medir certo, evite usar o PC até acabar.</p>
          <button class="btn sec" onclick={() => agir(apagar("/api/desempenho/teste"))}>Cancelar</button>
        </div>
      {:else if r}
        <div class="resultado entrada">
          <h2>{{ forte: "PC forte para IA", medio: "PC bom para IA", leve: "PC mais leve para IA" }[r.classe]}</h2>
          <p class="meta">{r.processador} · {r.nucleos_do_pc} núcleos · {gb(r.memoria)} de memória{r.placas.length ? ` · ${r.placas.join(", ")}` : ""}</p>
          <p class="veredito">{r.juntas > 1 ? `${r.juntas} IAs ao mesmo tempo rendem ${ganho(r.por_juntas[r.juntas])}% a mais aqui. Em Força total, elas trabalham juntas.`
            : maior > r.por_juntas[1] * 1.03 ? "IAs juntas renderam pouco a mais aqui e deixam cada foto mais lenta. O app usa uma de cada vez." : "Aqui, uma IA de cada vez é o mais rápido."}</p>
          <div class="corridas">
            {#each juntas as j, i}
              <div class="corrida" class:campea={j.n === r.juntas}>
                <span>{j.n === 1 ? "1 IA" : `${j.n} IAs juntas`}</span>
                <div class="pista"><i style="width:{(j.v / maior) * 100}%;animation-delay:{i * 120}ms"></i></div>
                <b>{j.n === 1 ? "base" : ganho(j.v) === 0 ? "igual" : `${ganho(j.v) > 0 ? "+" : "−"}${Math.abs(ganho(j.v))}%`}</b>
              </div>
            {/each}
          </div>
          <ul class="fatos">
            <li><b>{r.fios} de {r.nucleos_do_pc}</b> núcleos dão a maior velocidade</li>
            <li><b>{r.memoria_gbs ? `${numero(r.memoria_gbs)} GB/s` : "—"}</b> de velocidade da memória</li>
            <li><b>{r.placa ? `${numero(Math.round((r.placa / r.velocidade) * 10) / 10)}x` : "Sem ganho"}</b> {r.placa ? r.placa_bloco ? "mais rápida que o processador: a varinha usa a placa de vídeo" : "a velocidade do processador, na placa de vídeo" : "na placa de vídeo"}</li>
          </ul>
          {#if s.mudou}<p class="aviso-teste">Você trocou alguma peça do PC. Vale repetir o teste.</p>{/if}
          {#if r.outros > 20}<p class="aviso-teste">Outro programa usava {r.outros}% do processador durante o teste. Repita com ele fechado para um resultado melhor.</p>{/if}
          <div class="acoes" style="justify-content:flex-start"><button class="btn sec" onclick={() => agir(post("/api/desempenho/teste"))}><Icone nome="recomecar" tamanho={18} />Repetir o teste</button>
            <span class="meta">Feito em {r.quando.slice(8, 10)}/{r.quando.slice(5, 7)} às {r.quando.slice(11, 16)}</span></div>
        </div>
      {:else}
        <div class="convite">
          <div class="medidor pequeno" aria-hidden="true"><svg viewBox="0 0 300 300"><circle class="trilho" cx="150" cy="150" r="130" /></svg><div class="centro"><b>2:00</b></div></div>
          <div><h2>Testar este PC</h2>
            <p class="meta">Mede o processador, a memória e a placa de vídeo, e descobre se vale rodar uma, duas ou três IAs juntas. Depois o app passa a usar o melhor ajuste.</p>
            <button class="btn" onclick={() => agir(post("/api/desempenho/teste"))}><Icone nome="play" tamanho={18} />Começar o teste</button></div>
        </div>
      {/if}
    </div>
  {/if}
</div>

<style>
  .modos { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; max-width: 920px; margin-top: 18px; }
  .modo { text-align: left; background: var(--painel); border: 1px solid var(--borda); border-radius: 16px; padding: 16px; color: var(--texto); cursor: pointer; display: flex; flex-direction: column; gap: 6px;
    transition: border-color .2s, background .2s, transform .2s; }
  .modo:hover { background: var(--hover); }
  .modo:active { transform: scale(.98); }
  .modo.ativo { border-color: var(--destaque); box-shadow: inset 0 0 0 1px var(--destaque); background: var(--sel-fundo); }
  .modo b { font-size: 15px; font-weight: 600; }
  .modo small { color: var(--suave); font-size: 13px; line-height: 1.4; }
  .barras { display: flex; align-items: flex-end; gap: 4px; height: 24px; margin-bottom: 4px; }
  .barras i { width: 7px; border-radius: 3px; background: var(--borda); transform-origin: bottom; }
  .barras i:nth-child(1) { height: 9px; } .barras i:nth-child(2) { height: 16px; } .barras i:nth-child(3) { height: 24px; }
  .barras i.cheia { background: var(--destaque); }
  .ativo .barras i.viva { animation: respirar 2.4s ease-in-out infinite; } .barras i.viva:nth-child(2) { animation-delay: .25s !important; } .barras i.viva:nth-child(3) { animation-delay: .5s !important; }
  @keyframes respirar { 50% { transform: scaleY(.45); } }
  .jogo { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; max-width: 920px; margin-top: 16px; padding: 16px 20px; border-radius: 16px; background: var(--painel); border: 1px solid var(--borda); }
  .ic-jogo { color: var(--suave); display: inline-flex; transition: color .25s; } .ligado .ic-jogo { color: var(--destaque); }
  .jogo-texto { flex: 1; min-width: 220px; } .jogo-texto b { font-weight: 600; font-size: 15px; } .jogo-texto small { display: block; margin-top: 3px; color: var(--suave); font-size: 13px; line-height: 1.4; }
  .escolha { display: flex; padding: 4px; border-radius: 22px; background: var(--painel2); }
  .escolha button { border: 0; background: transparent; color: var(--suave); font: inherit; font-size: 14px; padding: 8px 18px; border-radius: 18px; cursor: pointer; transition: background .2s, color .2s; }
  .escolha button.ativa { background: var(--destaque); color: var(--fundo); font-weight: 600; }
  :global([data-tema="claro"]) .escolha button.ativa { color: #fff; }
  .placa-ia { max-width: 920px; margin-top: 16px; padding: 16px 20px; border-radius: 16px; background: var(--painel); border: 1px solid var(--borda); }
  .placa-topo { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
  .ias { list-style: none; margin: 14px 0; padding: 0; }
  .ias li { display: flex; justify-content: space-between; gap: 16px; padding: 9px 0; border-top: 1px solid var(--borda); font-size: 14px; }
  .ias b { font-weight: 400; color: var(--suave); text-align: right; } .ias .vale b { color: var(--ok); font-weight: 600; }
  .placa-pe { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
  .agora { display: flex; align-items: center; gap: 10px; margin: 16px 0 4px; }
  .agora b { color: var(--texto); font-weight: 600; }
  .ponto { width: 9px; height: 9px; border-radius: 50%; background: var(--destaque); flex: none; }
  .ponto.forca { background: var(--ok); } .ponto.pausa { background: var(--alerta); }

  .palco { max-width: 920px; margin-top: 22px; background: var(--painel); border: 1px solid var(--borda); border-radius: 24px; padding: 28px; display: flex; gap: 36px; align-items: center; flex-wrap: wrap; }
  .palco h2 { margin: 0; font-size: 22px; font-weight: 500; }
  .medidor { position: relative; width: min(300px, 100%); aspect-ratio: 1; flex: none; }
  .medidor.pequeno { width: 130px; } .pequeno .centro b { font-size: 26px; }
  .medidor svg { width: 100%; height: 100%; display: block; }
  .trilho { fill: none; stroke: var(--painel2); stroke-width: 9; }
  .arco { fill: none; stroke-width: 9; stroke-linecap: round; transform: rotate(-90deg); transform-origin: 150px 150px; }
  .vidro { fill: #1d1b3a; }
  .onda { animation: onda 3.2s linear infinite; opacity: .8; }
  .onda.tras { animation: onda 5.1s linear infinite reverse; opacity: .4; }
  @keyframes onda { to { transform: translateX(-300px); } }
  .centro { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; pointer-events: none; }
  .centro b { font-size: 58px; font-weight: 300; line-height: 1; font-variant-numeric: tabular-nums; }
  .centro span { font-size: 14px; margin-top: 6px; }
  .rodando .centro { color: #fff; text-shadow: 0 1px 12px rgba(20,10,60,.75); }
  .lado { flex: 1; min-width: 260px; display: flex; flex-direction: column; gap: 14px; align-items: flex-start; }
  .etapas { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 9px; color: var(--suave); }
  .etapas li { display: flex; align-items: center; gap: 10px; transition: color .4s; }
  .etapas i { width: 20px; height: 20px; border-radius: 50%; border: 2px solid var(--borda); display: grid; place-items: center; flex: none; transition: background .4s, border-color .4s; }
  .etapas .atual { color: var(--texto); } .etapas .atual i { border-color: var(--destaque); border-right-color: transparent; animation: girar 1s linear infinite; }
  .etapas .feita i { background: var(--ok); border-color: var(--ok); color: var(--fundo); }
  .viva { width: 100%; height: 64px; }
  .entrada { animation: entrar .5s cubic-bezier(.2,.8,.2,1); }
  @keyframes entrar { from { opacity: 0; transform: translateY(10px); } }
  .convite { display: flex; gap: 28px; align-items: center; flex-wrap: wrap; } .convite > div:last-child { flex: 1; min-width: 240px; } .convite p { max-width: 56ch; line-height: 1.5; }
  .resultado { width: 100%; }
  .veredito { font-size: 16px; margin: 18px 0 12px; }
  .corridas { display: flex; flex-direction: column; gap: 10px; }
  .corrida { display: grid; grid-template-columns: 110px 1fr 56px; gap: 14px; align-items: center; color: var(--suave); }
  .corrida b { text-align: right; font-weight: 500; font-variant-numeric: tabular-nums; }
  .pista { height: 12px; border-radius: 6px; background: var(--painel2); overflow: hidden; }
  .pista i { display: block; height: 100%; border-radius: 6px; background: var(--fraco); transform-origin: left; animation: encher .9s cubic-bezier(.2,.8,.2,1) backwards; }
  .campea { color: var(--texto); } .campea .pista i { background: linear-gradient(90deg, #8ab4f8, #c58af9); }
  @keyframes encher { from { transform: scaleX(0); } }
  .fatos { list-style: none; padding: 0; margin: 22px 0 18px; display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 16px; color: var(--suave); font-size: 13px; line-height: 1.4; }
  .fatos b { display: block; color: var(--texto); font-size: 20px; font-weight: 500; }
  .aviso-teste { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; background: var(--painel2); border-radius: 12px; padding: 12px 16px; margin: 0 0 14px; }
  @media (prefers-reduced-motion: reduce) { .onda, .barras i, .entrada, .pista i, .etapas i { animation: none !important; } }
</style>
