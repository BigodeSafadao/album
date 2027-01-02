<script>
  // Visualizador: foto ou vídeo em tela cheia, com zoom, informações, favoritar, lixeira e álbuns.
  import { onDestroy, onMount } from "svelte";
  import Icone from "./Icone.svelte";
  import { api, apagar, miniatura, patch, post } from "../lib/api.js";
  import { acao, app, avisar, baixarMidias, dadosMudaram, excluirParaSempre, ir as irPara, mostrarNaPasta } from "../lib/estado.svelte.js";
  import { IDX as I } from "../lib/linha.js";
  import { criarPlayer } from "../lib/player.js";
  import { decolar, miniaturaNaTela, pousar, semAnimacao } from "../lib/voo.js";
  import { corrigirTrancada, moverParaTrancada } from "../lib/selecao.js";
  import { dataLonga, digitando, duracao, NOMES, Prefs, tamanho } from "../lib/util.js";

  const FORMATOS_NAVEGADOR = new Set(["JPEG", "PNG", "GIF", "WEBP", "AVIF", "BMP"]);
  const grade = app.visor.grade;
  const tela = app.rota.tela;
  const lixoTrancada = tela === "trancada" && !!app.trancada && app.trancada.vista === "lixeira";      // a lixeira de dentro da Pasta trancada

  let el, area;
  let atual = $state(null);             // { id, chave, i }
  let det = $state(null);
  let rostosFoto = $state([]);     // Etapa 7.2: quem aparece nesta foto
  let textoFoto = $state("");      // Etapa 7.3: o texto escrito na foto, lido pela IA
  function copiarTexto() {
    if (!textoFoto) return;
    (navigator.clipboard ? navigator.clipboard.writeText(textoFoto) : Promise.reject())
      .then(() => avisar("Texto copiado")).catch(() => avisar("Não deu para copiar: selecione o texto e use Ctrl+C"));
  }
  let listaPessoas = $state(null);
  async function carregarPessoas() {
    if (listaPessoas) return;
    try { listaPessoas = (await api("/api/pessoas?ocultas=true")).pessoas; } catch (e) { listaPessoas = []; }
  }
  async function escolherPessoa(r, valor) {
    if (!valor) return;
    try {
      const corpo = valor === "nova" ? { nova: true } : { pessoa_id: +valor };
      const res = await post(`/api/rostos/${r.id}/pessoa`, corpo);
      const nome = valor === "nova" ? null : (listaPessoas.find((p) => p.id === +valor) || {}).nome || null;
      rostosFoto = rostosFoto.map((x) => (x.id === r.id ? { ...x, pessoa_id: res.pessoa_id, nome, manual: 1 } : x));
      listaPessoas = null; dadosMudaram();
      avisar(valor === "nova" ? "Pessoa nova criada: dê o nome em Pessoas" : `Agora é ${nome || "essa pessoa"}`);
    } catch (e) { avisar(e.message); }
  }
  async function naoEh(r) {
    try {
      await post(`/api/rostos/${r.id}/pessoa`, { pessoa_id: null });
      rostosFoto = rostosFoto.map((x) => (x.id === r.id ? { ...x, pessoa_id: null, nome: null, manual: 1 } : x));
      avisar(r.nome ? `Tirado de ${r.nome}` : "Tirado dessa pessoa"); dadosMudaram();
    } catch (e) { avisar(e.message); }
  }
  let descricao = $state("");
  // v0.19.0: a legenda que a IA escreve para a foto. Só é pedida com o painel aberto.
  let frase = $state(null);
  $effect(() => {
    const id = infoAberta && tela !== "lixeira" && atual && atual.id;
    frase = null;
    if (!id) return;
    let vale = true;
    api(`/api/midias/${id}/frase`).then((r) => { if (vale) frase = r; }).catch(() => {});
    return () => { vale = false; };
  });
  function guardarFrase() {
    if (!det || !frase.texto) return;
    descricao = frase.texto;
    salvarDescricao();
  }
  async function fraseErrada() {
    const id = det.id, antes = frase;
    frase = { ...frase, texto: null, motivo: "negada" };
    try { await apagar(`/api/midias/${id}/frase`); avisar("Legenda tirada. Você pode escrever a sua."); }
    catch (e) { frase = antes; avisar(e.message); }
  }
  async function naoEhIntima() {
    try { await post("/api/privacidade/responder", { ids: [det.id], sim: false }); frase = await api(`/api/midias/${det.id}/frase`); avisar("Anotado. Isso também ensina a IA com as parecidas."); }
    catch (e) { avisar(e.message); }
  }
  const pedirFrase = async () => { try { frase = await post(`/api/midias/${det.id}/frase`); } catch (e) { avisar(e.message); } };
  let infoAberta = $state(Prefs.ler("info", false));
  let menu = $state(false);
  let calmo = $state(false);
  let liveTocando = $state(false);
  let ehVideo = $state(false);
  let nivelZoom = $state("");
  let titulo = $state("");               // episódio da série ("Episódio 3 · ...")
  let contagem = $state(null);           // { segundos, nome } antes de passar para o próximo episódio
  let novoMarcador = $state("");
  let vez = 0, player = null, contagemTimer = null;
  let todosMarcadores = $state([]);
  // zoom e posição da foto (mexem a cada movimento do mouse: fora do estado reativo)
  let quadro = null, dims = null, encaixe = 1, zoom = 1, offX = 0, offY = 0, originalPedido = false;
  // v0.15.0: aprimorar com IA. fase: null | "fila" | "trabalhando" | "pronta"; vendo = a aprimorada está na tela
  let apr = $state({ fase: null, fracao: 0 }), vendoApr = $state(false), comparando = $state(false), aprTimer = null, imgApr = null, dimsOrig = null;
  let arrasto = null, apertou = null, calmoTimer = null, zoomTimer = null, observador = null;

  // ------------------------------------------------------------------ abrir / fechar

  onMount(() => {
    history.pushState({ visor: true }, "");
    window.addEventListener("popstate", aoVoltar);
    observador = new ResizeObserver(() => { if (quadro) { encaixar(); aplicar(); } });
    observador.observe(area);
    mostrar(app.visor.chave, app.visor.i);
    acordar();
    abrirVoando();
    api("/api/marcadores").then((m) => (todosMarcadores = m)).catch(() => {});
  });
  onDestroy(() => {
    window.removeEventListener("popstate", aoVoltar);
    observador && observador.disconnect();
    clearTimeout(calmoTimer); clearTimeout(aprTimer);
    pararContagem();
    if (player) { player.destruir(); player = null; }
  });
  function aoVoltar() { fechar(true); }

  // v0.17.0: a foto cresce a partir da miniatura e volta para ela ao fechar.
  let abrindo = $state(false);
  const noQuadro = (w, h) => {
    const r = area.getBoundingClientRect(), e = Math.min(r.width / w, r.height / h, ehVideo ? Infinity : 1);
    return { x: r.left + (r.width - w * e) / 2, y: r.top + (r.height - h * e) / 2, w: w * e, h: h * e };
  };
  async function abrirVoando() {
    const mini = atual && !semAnimacao() && miniaturaNaTela(atual.id);
    if (!mini) return;
    const it = itemAtual(), w = (it && it[I.LARG]) || mini.nw, h = (it && it[I.ALT]) || mini.nh;
    if (!w || !h) return;
    abrindo = true;
    const tirar = await decolar(miniatura(atual.id), noQuadro(w, h), mini);
    abrindo = false;
    requestAnimationFrame(() => requestAnimationFrame(tirar));
  }
  function fecharVoando() {
    if (!atual || semAnimacao()) return;
    const v = ehVideo && area.querySelector("video");
    const r = quadro ? quadro.getBoundingClientRect() : v && v.videoWidth ? noQuadro(v.videoWidth, v.videoHeight) : null;
    pousar(miniatura(atual.id, "p"), r, atual.id);
  }

  function fechar(peloHistorico) {
    if (!app.visor) return;
    const ref = atual && (grade.localizar(atual.id) || atual);
    fecharVoando();
    app.visor = null;
    if (!peloHistorico) history.back();
    if (ref) grade.revelar(ref.chave, ref.i);
    grade.focar();
  }

  function acordar() {
    calmo = false;
    clearTimeout(calmoTimer);
    calmoTimer = setTimeout(() => { if (!menu) calmo = true; }, 2500);
  }

  const itemAtual = () => (atual ? grade.item(atual.chave, atual.i) : null);
  const posAtual = () => (atual ? grade.localizar(atual.id) || atual : null);

  // ------------------------------------------------------------------ mostrar uma mídia

  function mostrar(chave, i) {
    const it = grade.item(chave, i);
    if (!it) { fechar(); return; }
    const id = it[I.ID];
    atual = { id, chave, i };
    const minha = ++vez;
    det = null; menu = false; liveTocando = false;
    clearTimeout(aprTimer); apr = { fase: null, fracao: 0 }; vendoApr = comparando = false; imgApr = null; dimsOrig = null;
    pararContagem();
    if (player) { player.destruir(); player = null; }
    titulo = grade.rotulo ? grade.rotulo(id) : "";
    area.innerHTML = "";
    quadro = null; zoom = 1; originalPedido = false; nivelZoom = "";
    ehVideo = !!it[I.VIDEO];

    if (ehVideo) {
      dims = null;
      const caixa = document.createElement("div");
      caixa.className = "caixa-video";
      caixa.style.cssText = "position:absolute;inset:0;display:flex;align-items:center;justify-content:center";
      const v = document.createElement("video");
      v.playsInline = true;
      v.poster = `/api/midias/${id}/miniatura?tamanho=p`;
      caixa.appendChild(v);
      area.appendChild(caixa);
      // Passando rápido de um para outro com as setas: só começa a carregar o vídeo em que você parou.
      setTimeout(() => abrirPlayer(caixa, v, id, minha), 120);
    } else {
      dims = it[I.LARG] && it[I.ALT] ? { w: it[I.LARG], h: it[I.ALT] } : null;
      quadro = document.createElement("div");
      quadro.className = "quadro";
      const baixa = new Image(); baixa.alt = ""; baixa.src = `/api/midias/${id}/miniatura`;
      const alta = new Image(); alta.alt = ""; alta.className = "cima";
      const medidas = (img) => { if (!dims && minha === vez) { dims = { w: img.naturalWidth, h: img.naturalHeight }; encaixar(); aplicar(); } };
      alta.onload = () => { alta.classList.add("ok"); medidas(alta); };
      baixa.onload = () => medidas(baixa);
      alta.src = `/api/midias/${id}/miniatura?tamanho=p`;
      quadro.append(baixa, alta);
      area.appendChild(quadro);
      if (dims) { encaixar(); aplicar(); }
    }
    api(`/api/midias/${id}/detalhes`).then((d) => {
      if (minha !== vez) return;
      det = d; descricao = d.descricao || "";
      if (d.aprimorada) { apr = { fase: "pronta", fracao: 1, ...d.aprimorada }; if (Prefs.ler("aprimorada.sozinha", false)) mostrarAprimorada(true); }
      else if (d.tipo === "foto") api(`/api/midias/${id}/aprimorar`).then((e) => { if (minha === vez && (e.fase === "fila" || e.fase === "trabalhando")) { apr = e; acompanharApr(id, minha, false); } }).catch(() => {});
    }).catch((e) => { if (minha === vez) avisar(e.message); });
    rostosFoto = [];
    api(`/api/midias/${id}/rostos`).then((r) => { if (minha === vez) rostosFoto = r; }).catch(() => {});
    textoFoto = "";
    api(`/api/midias/${id}/texto`).then((r) => { if (minha === vez) textoFoto = r.texto || ""; }).catch(() => {});
    preCarregar(chave, i);
    acordar();
  }

  function mostrarId(id) {
    const p = grade.localizar(id);
    if (p) mostrar(p.chave, p.i); else fechar();
  }

  async function ir(passo) {
    const p = posAtual();
    if (!p) return;
    const r = await grade.vizinho(p.chave, p.i, passo);
    if (!r || !app.visor) return;
    mostrar(r.chave, r.i);
    if (quadro && !semAnimacao()) quadro.animate([{ opacity: .35, translate: `${passo * 36}px 0` }, { opacity: 1, translate: "0 0" }], { duration: 200, easing: "cubic-bezier(.22,.8,.24,1)" });
  }

  async function preCarregar(chave, i) {
    for (const passo of [1, -1]) {
      const r = await grade.vizinho(chave, i, passo);
      const it = r && grade.item(r.chave, r.i);
      if (it && !it[I.VIDEO]) new Image().src = `/api/midias/${it[I.ID]}/miniatura?tamanho=p`;
    }
  }

  async function abrirPlayer(caixa, v, id, minha) {
    if (minha !== vez || !app.visor) return;
    try {
      const prox = grade.sequencia ? await grade.vizinho(atual.chave, atual.i, 1) : null;
      const proxItem = prox && grade.item(prox.chave, prox.i);
      const p = await criarPlayer(caixa, id, {
        poster: v.poster,
        seguinte: proxItem && grade.rotulo ? (grade.rotulo(proxItem[I.ID]) || "").split(" · ")[0] : null,
        aoSeguinte: () => ir(1),
        aoFora: () => fechar(),
        aoTerminar: () => fimDoVideo(),
        aoErro: (msg) => mostrarProblema(caixa, id, msg),
        avisar,
      });
      if (minha !== vez || !app.visor) { p.destruir(); return; }
      player = p;
      v.remove();
    } catch (e) {
      if (minha !== vez || !app.visor) return;
      // O player do app não abriu (ex.: HD desconectado, mas existe uma cópia pronta): tenta o do navegador.
      v.controls = true; v.autoplay = true;
      v.onerror = () => problemaVideo(v, id, minha, e.message);
      v.onended = () => fimDoVideo();
      v.src = `/api/midias/${id}/video`;
    }
  }

  // Fim do vídeo numa série: conta 5 segundos e passa para o próximo episódio.
  async function fimDoVideo() {
    if (atual) Prefs.gravar("visto." + atual.id, true);
    if (!grade.sequencia || !atual) return;
    const r = await grade.vizinho(atual.chave, atual.i, 1);
    const it = r && grade.item(r.chave, r.i);
    if (!it) return;
    contagem = { segundos: 5, nome: (grade.rotulo && grade.rotulo(it[I.ID])) || "Próximo vídeo" };
    contagemTimer = setInterval(() => {
      if (!contagem) return pararContagem();
      contagem.segundos--;
      if (contagem.segundos <= 0) { pararContagem(); ir(1); }
    }, 1000);
  }
  function pararContagem() { clearInterval(contagemTimer); contagemTimer = null; contagem = null; }

  function mostrarProblema(caixa, id, msg) {
    const aviso = document.createElement("div");
    aviso.className = "aviso";
    aviso.innerHTML = `<div></div><button class="btn" data-a="original">Abrir original</button> <button class="btn sec" data-a="pasta">Mostrar na pasta</button>`;
    aviso.firstChild.textContent = msg;
    aviso.addEventListener("click", (e) => {
      const a = e.target.closest("[data-a]");
      if (a && a.dataset.a === "original") abrirOriginal();
      if (a && a.dataset.a === "pasta") mostrarNaPasta(id);
    });
    caixa.innerHTML = "";
    caixa.appendChild(aviso);
  }

  async function problemaVideo(v, id, minha, detalhe) {
    let msg = detalhe || "Não consegui tocar este vídeo.";
    if (!detalhe) try {
      const r = await fetch(`/api/midias/${id}/video`, { headers: { Range: "bytes=0-0" } });
      if (!r.ok) msg = (await r.json()).detail || msg;
      else msg += " O formato pode não ser aceito pelo navegador.";
    } catch (e) {}
    if (minha !== vez || !app.visor) return;
    const aviso = document.createElement("div");
    aviso.className = "aviso";
    aviso.innerHTML = `<div></div><button class="btn" data-a="original">Abrir original</button> <button class="btn sec" data-a="pasta">Mostrar na pasta</button>`;
    aviso.firstChild.textContent = msg;
    aviso.addEventListener("click", (e) => {
      const a = e.target.closest("[data-a]");
      if (a && a.dataset.a === "original") abrirOriginal();
      if (a && a.dataset.a === "pasta") mostrarNaPasta(id);
    });
    v.replaceWith(aviso);
  }

  // ------------------------------------------------------------------ zoom

  // ------------------------------------------------------------------ aprimorar com IA

  let balao = $state(""), balaoTimer;
  async function aprimorar() {
    if (!det || det.tipo !== "foto" || !quadro) return;
    menu = false;
    if (apr.fase === "pronta") return mostrarAprimorada(!vendoApr);
    if (apr.fase) return;
    const id = det.id, minha = vez;
    apr = { fase: "fila", fracao: 0 };
    try {
      const e = await post(`/api/midias/${id}/aprimorar`);
      if (minha !== vez) return;
      apr = e;
      if (e.aviso) { clearTimeout(balaoTimer); balao = e.aviso; balaoTimer = setTimeout(() => (balao = ""), 5000); }
      if (e.fase === "pronta") mostrarAprimorada(true); else acompanharApr(id, minha, true);
    } catch (e) { if (minha === vez) apr = { fase: null, fracao: 0 }; avisar(e.message, { ms: 6000 }); }
  }
  function acompanharApr(id, minha, mostrar) {
    clearTimeout(aprTimer);
    aprTimer = setTimeout(async () => {
      try {
        const e = await api(`/api/midias/${id}/aprimorar`);
        if (minha !== vez) return;
        if (e.fase === "erro") { apr = { fase: null, fracao: 0 }; avisar(e.erro || "Não deu para aprimorar esta foto.", { ms: 7000 }); return; }
        if (e.fase === "nada") { apr = { fase: null, fracao: 0 }; return; }
        apr = e;
        if (e.fase === "pronta") { mostrarAprimorada(true); return; }
      } catch (e) {}
      if (minha === vez) acompanharApr(id, minha, mostrar);
    }, 400);
  }
  function cancelarApr() {
    clearTimeout(aprTimer);
    fetch(`/api/midias/${det.id}/aprimorar`, { method: "DELETE" }).catch(() => {});
    apr = { fase: null, fracao: 0 };
  }
  function mostrarAprimorada(sim) {
    if (!quadro || !det) return;
    const trocar = (d) => {                 // a aprimorada é maior: o tamanho na tela e o zoom acompanham
      if (!d) return;
      dims = d; encaixar(); aplicar();
    };
    if (!sim) { vendoApr = false; if (imgApr) imgApr.classList.remove("ok"); if (dimsOrig) trocar(dimsOrig); return; }
    vendoApr = true;
    if (!dimsOrig) dimsOrig = dims;
    const d = { w: apr.largura, h: apr.altura }, minha = vez;
    if (imgApr) { imgApr.classList.add("ok"); trocar(d); return; }
    imgApr = new Image(); imgApr.alt = ""; imgApr.className = "cima aprimorada";
    imgApr.onload = () => { if (minha === vez && vendoApr && imgApr) { imgApr.classList.add("ok"); trocar(d); } };
    imgApr.onerror = () => { if (minha === vez) { vendoApr = false; imgApr = null; apr = { fase: null, fracao: 0 }; avisar("Não consegui abrir a versão aprimorada."); } };
    imgApr.src = `/api/midias/${det.id}/aprimorada?v=${det.id}`;
    quadro.appendChild(imgApr);
  }
  function comparar(sim) { comparando = sim; if (imgApr) imgApr.style.visibility = sim ? "hidden" : ""; }
  async function salvarAprimorada() {
    try {
      const r = await post(`/api/midias/${det.id}/aprimorada/salvar`);
      setTimeout(dadosMudaram, 4000);
      avisar(`Cópia salva em ${r.pasta}`, { ms: 8000, rotulo: "Abrir pasta", acao: () => post("/api/criacoes/mostrar") });
    } catch (e) { avisar(e.message, { ms: 7000 }); }
  }

  function encaixar() {
    if (!quadro || !dims) return;
    const aw = area.clientWidth, ah = area.clientHeight;
    encaixe = Math.min(aw / dims.w, ah / dims.h, 1);     // foto pequena fica no tamanho real
    quadro.style.width = dims.w * encaixe + "px";
    quadro.style.height = dims.h * encaixe + "px";
    if (zoom <= 1.01) { zoom = 1; offX = (aw - dims.w * encaixe) / 2; offY = (ah - dims.h * encaixe) / 2; }
  }

  function aplicar() {
    if (!quadro || !dims) return;
    const aw = area.clientWidth, ah = area.clientHeight;
    const dw = dims.w * encaixe * zoom, dh = dims.h * encaixe * zoom;
    offX = dw <= aw ? (aw - dw) / 2 : Math.min(0, Math.max(aw - dw, offX));
    offY = dh <= ah ? (ah - dh) / 2 : Math.min(0, Math.max(ah - dh, offY));
    quadro.style.transform = `translate(${offX}px, ${offY}px) scale(${zoom})`;
    area.style.cursor = zoom > 1.01 ? "grab" : "";
    // Aproximou além da prévia (até 1920 px): busca o original, se o navegador sabe mostrar o formato.
    if (!originalPedido && Math.max(dw, dh) > 1920 * 1.05 && Math.max(dims.w, dims.h) > 1920 && det
        && det.original_disponivel && FORMATOS_NAVEGADOR.has(det.formato)) {
      originalPedido = true;
      const orig = new Image(); orig.alt = ""; orig.className = "cima";
      orig.onload = () => orig.classList.add("ok");
      orig.src = `/api/midias/${det.id}/original`;
      if (imgApr) quadro.insertBefore(orig, imgApr); else quadro.appendChild(orig);
    }
  }

  function pontoDe(e) {
    const r = area.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  function zoomEm(novo, ponto) {
    if (!quadro || !dims) return;
    novo = Math.min(Math.max(novo, 1), Math.max(4, 6 / encaixe));
    const p = ponto || { x: area.clientWidth / 2, y: area.clientHeight / 2 };
    const u = (p.x - offX) / zoom, v = (p.y - offY) / zoom;
    zoom = novo;
    offX = p.x - u * zoom; offY = p.y - v * zoom;
    aplicar();
    nivelZoom = Math.round(zoom * encaixe * 100) + "%";
    clearTimeout(zoomTimer);
    zoomTimer = setTimeout(() => (nivelZoom = ""), 900);
  }

  function rodinha(e) {
    if (!quadro) return;
    e.preventDefault();
    zoomEm(zoom * Math.exp(-e.deltaY * 0.0015), pontoDe(e));
  }
  function duploClique(e) {
    if (!quadro) return;
    if (zoom > 1.01) zoomEm(1); else zoomEm(Math.max(2, 1 / encaixe), pontoDe(e));
  }
  function apertar(e) {
    apertou = { x: e.clientX, y: e.clientY };
    if (!quadro || zoom <= 1.01 || e.button !== 0) return;
    arrasto = { x: e.clientX, y: e.clientY, ox: offX, oy: offY };
    area.setPointerCapture(e.pointerId);
    area.style.cursor = "grabbing";
  }
  function mover(e) {
    if (!arrasto) return;
    offX = arrasto.ox + e.clientX - arrasto.x; offY = arrasto.oy + e.clientY - arrasto.y;
    aplicar();
  }
  function soltar() { arrasto = null; if (area) area.style.cursor = zoom > 1.01 ? "grab" : ""; }
  // Clique na parte preta em volta da foto ou do vídeo: fecha e volta para a linha do tempo.
  function cliqueNaArea(e) {
    menu = false;
    const parado = apertou && Math.hypot(e.clientX - apertou.x, e.clientY - apertou.y) < 6;
    if (parado && (e.target === area || e.target.classList.contains("caixa-video"))) fechar();
  }

  // ------------------------------------------------------------------ Live Photo, original

  function alternarLive() {
    if (!det || !det.live_video_id) return;
    const tocando = area.querySelector("video.live");
    if (tocando) { tocando.remove(); liveTocando = false; return; }
    const v = document.createElement("video");
    v.className = "live"; v.autoplay = true; v.playsInline = true;
    v.src = `/api/midias/${det.live_video_id}/video`;
    v.style.cssText = quadro ? `position:absolute;left:0;top:0;width:${quadro.style.width};height:${quadro.style.height};` +
      `transform:${quadro.style.transform};transform-origin:0 0;object-fit:cover;max-width:none;max-height:none` : "";
    const fim = () => { v.remove(); liveTocando = false; };
    v.onended = fim; v.onerror = () => { fim(); avisar("Não consegui tocar o vídeo desta Live Photo."); };
    area.appendChild(v);
    liveTocando = true;
  }

  async function abrirOriginal() {
    if (!atual) return;
    const r = await fetch(`/api/midias/${atual.id}/original`, { headers: { Range: "bytes=0-0" } });
    if (r.ok) window.open(`/api/midias/${atual.id}/original`, "_blank");
    else avisar((await r.json().catch(() => ({}))).detail || "Original indisponível.", { ms: 6000 });
  }

  // ------------------------------------------------------------------ organizar

  // Ações que tiram a foto desta tela (ex.: arquivar estando em Fotos): mostra a vizinha em seguida.
  async function tirarDaTela(fazer) {
    const p = posAtual();
    if (!p) return;
    const viz = (await grade.vizinho(p.chave, p.i, 1)) || (await grade.vizinho(p.chave, p.i, -1));
    const proximo = viz ? grade.item(viz.chave, viz.i)[I.ID] : null;
    await fazer();
    if (proximo) mostrarId(proximo); else fechar();
  }

  async function favoritar() {
    if (!det) return;
    const nome = det.favorito ? "desfavoritar" : "favoritar";
    if (tela === "favoritos" && nome === "desfavoritar") return tirarDaTela(() => acao([det.id], nome));
    await acao([det.id], nome);
    det.favorito = det.favorito ? 0 : 1;
  }
  function lixeira() {
    if (!det) return;
    if (tela === "lixeira" || lixoTrancada) return excluirParaSempre([det.id], () => {});
    return tirarDaTela(() => acao([det.id], "lixeira"));
  }
  function restaurar() { if (det) tirarDaTela(() => acao([det.id], "restaurar")); }
  async function arquivar() {
    if (!det) return;
    const nome = det.arquivada ? "desarquivar" : "arquivar";
    if ((tela === "fotos" && nome === "arquivar") || (tela === "arquivo" && nome === "desarquivar")) {
      return tirarDaTela(() => acao([det.id], nome));
    }
    await acao([det.id], nome);
    det.arquivada = det.arquivada ? 0 : 1;
  }
  function album() { if (det) { menu = false; app.dialogo = { tipo: "album", ids: [det.id] }; } }
  function trancar() { if (!det) return; menu = false; const id = det.id; moverParaTrancada([id], () => tirarDaTela(async () => {})); }
  async function destrancar() {
    if (!det) return;
    const id = det.id;
    await tirarDaTela(async () => { await post("/api/trancada/tirar", { ids: [id] }); dadosMudaram(); avisar("Voltou para Fotos"); });
  }
  function naoEhIntimo() { if (det) { const id = det.id; tirarDaTela(() => corrigirTrancada([id], false)); } }
  function editarData() {
    if (!det) return;
    menu = false;
    const ref = det.id;
    app.dialogo = { tipo: "data", ids: [det.id], data: det.data_local,
                    aoTerminar: () => api(`/api/midias/${ref}/detalhes`).then((d) => { if (det && det.id === ref) det = d; }) };
  }
  async function adicionarMarcador() {
    const nome = novoMarcador.trim();
    if (!det || !nome) return;
    try {
      await post("/api/marcadores", { ids: [det.id], nome });
      novoMarcador = "";
      det = await api(`/api/midias/${det.id}/detalhes`);
      dadosMudaram();
    } catch (e) { avisar(e.message); }
  }
  async function tirarMarcador(m) {
    try {
      await post(`/api/marcadores/${m.id}/remover`, { ids: [det.id] });
      det.marcadores = det.marcadores.filter((x) => x.id !== m.id);
      dadosMudaram();
    } catch (e) { avisar(e.message); }
  }

  async function salvarDescricao() {
    if (!det || (det.descricao || "") === descricao.trim()) return;
    try { const m = await patch(`/api/midias/${det.id}`, { descricao }); det.descricao = m.descricao; avisar("Descrição salva"); }
    catch (e) { avisar(e.message); }
  }

  function editarLugar() {
    if (!det) return;
    menu = false;
    const ref = det.id;
    app.dialogo = { tipo: "lugar", ids: [det.id], lugar: det.lugar, temGps: det.latitude != null,
                    aoTerminar: () => api(`/api/midias/${ref}/detalhes`).then((d) => { if (det && det.id === ref) det = d; }) };
  }
  function editarFoto() { if (det && det.tipo === "foto") { menu = false; app.editor = { id: det.id, nome: det.nome_original, disponivel: det.original_disponivel }; } }
  function verNoMapa() { const l = det.lugar; fechar(); setTimeout(() => { app.irNoMapa = { lat: l.lat, lon: l.lon }; irPara("mapa"); }, 80); }

  function alternarInfo() { infoAberta = !infoAberta; Prefs.gravar("info", infoAberta); }

  // ------------------------------------------------------------------ teclado

  function tecla(e) {
    if (app.dialogo || app.ajuda || app.editor || digitando(e)) return;
    const k = e.key;
    let feito = true;
    if (k === "Escape") {
      if (contagem) pararContagem();
      else if (menu) menu = false; else if (zoom > 1.01) zoomEm(1); else fechar();
    }
    else if (player && (k === "z" || k === "Z") && !e.ctrlKey) player.preencher();
    else if (player && (k === "q" || k === "Q")) player.melhorar();
    else if (player && (k === "j" || k === "J")) player.pular(-10);
    else if (player && (k === "l" || k === "L")) player.pular(10);
    else if (player && (k === "m" || k === "M")) player.mudo();
    else if (player && (k === "c" || k === "C")) player.legendas();
    else if (player && k === "Enter") player.telaCheia();
    else if (k === "ArrowRight") ir(1);
    else if (k === "ArrowLeft") ir(-1);
    else if (k === "i" || k === "I") alternarInfo();
    else if ((k === "q" || k === "Q") && !ehVideo) aprimorar();
    else if ((k === "e" || k === "E") && !ehVideo && tela !== "lixeira" && tela !== "trancada") editarFoto();
    else if (k === "+" || k === "=") zoomEm(zoom * 1.6);
    else if (k === "-") zoomEm(zoom / 1.6);
    else if (k === "0") zoomEm(1);
    else if (k === "f" || k === "F") { if (tela !== "lixeira" && tela !== "trancada") favoritar(); }
    else if (k === "Delete") lixeira();
    else if ((k === "n" || k === "N") && tela === "trancada" && !lixoTrancada) naoEhIntimo();
    else if (k === "A" && e.shiftKey) { if (tela !== "lixeira" && tela !== "trancada") arquivar(); }
    else if (k === "D" && e.shiftKey) { atual && baixarMidias([atual.id]); }
    else if (k === " ") {
      const v = area.querySelector("video:not(.live)");
      if (v) { if (v.paused) v.play(); else v.pause(); }
      else alternarLive();
    }
    else feito = false;
    if (feito) e.preventDefault();
  }

  // ------------------------------------------------------------------ painel de informações

  let info = $derived.by(() => {
    if (!det) return null;
    const d = det;
    const dt = dataLonga(d.data_local);
    const confianca = d.origem_data === "manual" ? "corrigida por você"
      : `veio de ${NOMES.origem_data[d.origem_data] || d.origem_data} · confiança ${d.confianca_data}%`;
    const mp = d.largura && d.altura ? (d.largura * d.altura / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " MP · " : "";
    const medidas = d.largura ? `${d.largura} × ${d.altura}` : "";
    const estadosVideo = {
      compativel: "Toca direto no app, e carrega inteiro ao abrir.",
      ok: `Cópia compatível criada para tocar no app (${d.video_codec || ""} → H.264). O original não foi alterado.`,
      pendente: "Carrega inteiro quando você abre.",
      longo: "O navegador não toca este formato: o app prepara o vídeo quando você abre, até 100%.",
      erro: "Este vídeo não abre: " + (d.video_erro || ""),
    };
    return {
      dia: dt.dia,
      sub: (d.precisao_data === "dia" ? "Só o dia é conhecido" : dt.hora) + " · " + confianca,
      arquivo: [d.tipo === "foto" ? mp + medidas : medidas, d.duracao_ms ? duracao(d.duracao_ms) : "", tamanho(d.tamanho), d.formato]
        .filter(Boolean).join(" · "),
      camera: [d.camera_marca, d.camera_modelo].filter(Boolean).join(" "),
      video: d.tipo === "video" ? { codecs: [d.video_codec, d.audio_codec].filter(Boolean).join(" + ") || "Vídeo", estado: estadosVideo[d.video_status] || "" } : null,
      origem: NOMES.origem[d.origem] || d.origem,
      pilha: d.pilha && d.pilha.length > 1 ? d.pilha.map(p => `${p.formato || "?"}${p.pilha_principal ? " (mostrado)" : ""}`).join(" + ") : "",
    };
  });
</script>

<svelte:window onkeydown={tecla} />

<!-- svelte-ignore a11y_interactive_supports_focus -->
<div class="visor" class:calmo class:abrindo bind:this={el} onmousemove={acordar} role="dialog" aria-modal="true" tabindex="-1">
  <div class="palco">
    <!-- svelte-ignore a11y_no_static_element_interactions, a11y_click_events_have_key_events -->
    <div class="area" style="position:absolute;inset:0" bind:this={area}
         ondragstart={(e) => e.preventDefault()} onwheel={rodinha} ondblclick={duploClique} onpointerdowncapture={apertar} onpointermove={mover}
         onpointerup={soltar} onpointercancel={soltar} onclick={cliqueNaArea}></div>
    <div class="barra">
      <button class="icone" title="Voltar (Esc)" onclick={() => fechar()}><Icone nome="voltar" /></button>
      <div class="titulo-visor">{titulo}</div>
      {#if det && det.live_video_id}
        <button class="live-btn" class:tocando={liveTocando} title="Tocar a Live Photo (Espaço)" onclick={alternarLive}>LIVE</button>
      {/if}
      {#if !ehVideo}
        <button class="icone" title="Afastar (−)" onclick={() => zoomEm(zoom / 1.6)}><Icone nome="afastar" /></button>
        <button class="icone" title="Aproximar (+)" onclick={() => zoomEm(zoom * 1.6)}><Icone nome="aproximar" /></button>
      {/if}
      {#if tela === "trancada" && !lixoTrancada}
        <button class="pilula-visor" title="A IA errou: volta para Fotos, e ela aprende (N)" onclick={naoEhIntimo}>Não é íntimo</button>
        <button class="icone" title="Tirar da pasta trancada, sem ensinar a IA" onclick={destrancar}><Icone nome="cadeadoAberto" /></button>
        <button class="icone perigoso" title="Apagar: vai para a lixeira da Pasta trancada (Delete)" onclick={lixeira}><Icone nome="lixeira" /></button>
      {:else if tela === "lixeira" || lixoTrancada}
        <button class="icone" title="Restaurar" onclick={restaurar}><Icone nome="restaurar" /></button>
        <button class="icone perigoso" title="Excluir para sempre (Delete)" onclick={lixeira}><Icone nome="excluirSempre" /></button>
      {:else}
        <button class="icone" class:favorito={det && det.favorito} title={det && det.favorito ? "Tirar dos favoritos (F)" : "Favoritar (F)"} onclick={favoritar}><Icone nome={det && det.favorito ? "estrelaCheia" : "estrela"} /></button>
        <button class="icone perigoso" title="Mandar para a lixeira (Delete)" onclick={lixeira}><Icone nome="lixeira" /></button>
      {/if}
      {#if det && det.tipo === "foto" && tela !== "trancada" && tela !== "lixeira"}
        <button class="icone" class:ligado={vendoApr} disabled={apr.fase === "fila" || apr.fase === "trabalhando"}
                title={apr.fase === "pronta" ? (vendoApr ? "Ver a original (Q)" : "Ver a versão aprimorada (Q)") : "Aprimorar com IA: mais nitidez e resolução (Q)"}
                onclick={aprimorar}><Icone nome="varinha" /></button>
        <button class="icone" title="Editar (E): a original não muda" onclick={editarFoto}><Icone nome="ajustes" /></button>
      {/if}
      {#if det && tela !== "trancada" && tela !== "lixeira"}
        <button class="icone" title="Fotos parecidas com esta (IA)" onclick={() => { const id = det.id; fechar(); setTimeout(() => irPara(`parecidas/${id}`), 80); }}><Icone nome="parecidas" /></button>
      {/if}
      <button class="icone" class:ligado={infoAberta} title="Informações (I)" onclick={alternarInfo}><Icone nome="info" /></button>
      <button class="icone" title="Mais opções" onclick={(e) => { e.stopPropagation(); menu = !menu; }}><Icone nome="mais" /></button>
    </div>
    <button class="seta esq" title="Anterior (←)" onclick={() => ir(-1)}><Icone nome="anterior" tamanho={30} /></button>
    <button class="seta dir" title="Próxima (→)" onclick={() => ir(1)}><Icone nome="proxima" tamanho={30} /></button>
    {#if balao && apr.fase}<div class="balao-apr" role="status">{balao}</div>{/if}
    {#if apr.fase === "fila" || apr.fase === "trabalhando"}
      <div class="pilula-apr"><span class="giro pequeno"></span><span>{apr.fase === "fila" ? "Preparando a IA…" : apr.fracao < 1 ? `Aprimorando ${Math.floor(apr.fracao * 100)}%` : "Terminando…"}</span>
        <i style="width:{apr.fracao * 100}%"></i><button onclick={cancelarApr}>Cancelar</button></div>
    {:else if vendoApr}
      <div class="pilula-apr pronta"><Icone nome="varinha" tamanho={18} /><span>{comparando ? "Original" : `Aprimorada · ${apr.largura} × ${apr.altura}`}</span>
        <button onpointerdown={() => comparar(true)} onpointerup={() => comparar(false)} onpointerleave={() => comparar(false)}>Segure para comparar</button>
        {#if tela !== "trancada"}<button onclick={salvarAprimorada}>Salvar cópia</button>{/if}
        <button onclick={() => mostrarAprimorada(false)}>Voltar à original</button></div>
    {/if}
    <div class="zoom-nivel" class:ver={!!nivelZoom}>{nivelZoom}</div>
    {#if contagem}
      <div class="proximo-ep">
        <div class="sub">A seguir em {contagem.segundos} s</div>
        <div class="nome">{contagem.nome}</div>
        <div class="acoes"><button class="btn" onclick={() => { pararContagem(); ir(1); }}>Assistir agora</button>
          <button class="btn sec" onclick={pararContagem}>Cancelar</button></div>
      </div>
    {/if}
    {#if menu}
      <div class="menu">
        {#if tela !== "lixeira" && tela !== "trancada"}
          <button onclick={album}><Icone nome="albumMais" tamanho={20} />Adicionar a um álbum</button>
          <button onclick={() => { menu = false; arquivar(); }}><Icone nome={det && det.arquivada ? "desarquivar" : "arquivar"} tamanho={20} />{det && det.arquivada ? "Desarquivar" : "Arquivar"}<span class="atalho">Shift+A</span></button>
        {/if}
        {#if tela !== "lixeira" && tela !== "trancada"}
          <button onclick={editarData}><Icone nome="calendario" tamanho={20} />Corrigir a data</button>
          <button onclick={trancar}><Icone nome="cadeado" tamanho={20} />Mover para a pasta trancada</button>
        {/if}
        <button onclick={() => { menu = false; atual && baixarMidias([atual.id]); }}><Icone nome="baixar" tamanho={20} />Baixar original<span class="atalho">Shift+D</span></button>
        <button onclick={() => { menu = false; atual && mostrarNaPasta(atual.id); }}><Icone nome="pasta" tamanho={20} />Mostrar na pasta</button>
        <button onclick={() => { menu = false; abrirOriginal(); }}><Icone nome="abrirNova" tamanho={20} />Abrir original numa nova aba</button>
      </div>
    {/if}
  </div>

  {#if infoAberta}
    <aside class="info">
      <div class="cab">Informações<span class="espaco"></span><button class="icone" title="Fechar (I)" onclick={alternarInfo}><Icone nome="fechar" /></button></div>
      {#if !det || !info}
        <div class="item"><div class="txt sub">Carregando…</div></div>
      {:else}
        {#if tela !== "lixeira"}
          {#if frase && frase.texto}
            {#key frase.texto}<div class="legenda-ia">
              <p>{frase.texto}</p>
              {#if frase.buscas.length}<div class="chips">{#each frase.buscas as b (b)}<a class="chip" title="Ver outras assim" href="#/busca/{encodeURIComponent(b)}" onclick={() => fechar()}>{b}</a>{/each}</div>{/if}
              <div class="rodape-ia"><Icone nome="ia" tamanho={16} /><span>Escrita pela IA</span><span class="espaco"></span>
                {#if (det.descricao || "") !== frase.texto}<button onclick={guardarFrase} title="Vira a descrição da foto, e você pode editar">Guardar</button>{/if}
                <button onclick={fraseErrada}>Está errada</button></div>
            </div>{/key}
          {:else if frase && frase.motivo === "negada"}
            <div class="item" style="padding-bottom:0"><button class="link-ia" onclick={pedirFrase}><Icone nome="ia" tamanho={16} />Mostrar a legenda da IA de novo</button></div>
          {:else if frase && frase.motivo === "preparando"}
            <div class="item sub" style="padding-bottom:0">A IA ainda não leu {det.tipo === "video" ? "este vídeo" : "esta foto"}. A legenda aparece depois.</div>
          {:else if frase && frase.motivo === "intima" && tela !== "trancada"}
            <div class="item sub" style="padding-bottom:0"><div>Sem legenda: a IA acha que pode ser íntima. <button class="link-ia" style="margin:0" onclick={naoEhIntima}>Não é íntima</button></div></div>
          {/if}
          <div class="item"><div class="txt" style="width:100%">
            <textarea class="descricao" placeholder="Adicionar uma descrição" bind:value={descricao} onblur={salvarDescricao}
                      onkeydown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.blur(); } }}></textarea>
          </div></div>
        {:else if det.na_lixeira_em}
          <div class="item"><div class="ic">🗑</div><div class="txt">Na lixeira desde {det.na_lixeira_em.slice(0, 10).split("-").reverse().join("/")}
            <div class="sub">Fica guardada até você restaurar ou excluir para sempre.</div></div></div>
        {/if}
        <div class="titulo-sec">Detalhes</div>
        <div class="item"><div class="ic">📅</div><div class="txt">{info.dia}<div class="sub">{info.sub}</div></div>
          {#if tela !== "lixeira"}<button class="icone pequeno" title="Corrigir a data" onclick={editarData}><Icone nome="editar" tamanho={18} /></button>{/if}</div>
        <div class="item"><div class="ic">{det.tipo === "video" ? "🎬" : "🖼"}</div><div class="txt">{det.nome_original || "—"}<div class="sub">{info.arquivo}</div></div></div>
        {#if info.camera || det.software}
          <div class="item"><div class="ic">📷</div><div class="txt">{info.camera || "Câmera desconhecida"}{#if det.software}<div class="sub">Programa: {det.software}</div>{/if}</div></div>
        {/if}
        {#if info.video}
          <div class="item"><div class="ic">▶</div><div class="txt">{info.video.codecs}<div class="sub">{info.video.estado}</div></div></div>
        {/if}
        <div class="item"><div class="ic">📍</div><div class="txt">
          {#if det.lugar && !det.lugar.sem}
            {det.lugar.nome}<div class="sub">{[det.lugar.estado, det.lugar.pais].filter(Boolean).join(", ")} · {det.lugar.origem === "foto" ? "GPS da foto"
              : det.lugar.origem === "voce" ? "marcado por você" : "provável: outra foto do mesmo momento foi tirada aqui"}</div>
            {#if tela !== "trancada"}<button class="link" onclick={verNoMapa}>Ver no mapa</button>{/if}
          {:else}<span class="sub">{det.lugar ? "Você disse que não tem lugar" : "Lugar desconhecido"}</span>{/if}</div>
          {#if tela !== "lixeira"}<button class="icone pequeno" title="Dizer onde foi" onclick={editarLugar}><Icone nome="editar" tamanho={18} /></button>{/if}</div>
        <div class="item"><div class="ic">🏷</div><div class="txt">{info.origem}{#if det.live_video_id}<div class="sub">Live Photo: foto + vídeo curto</div>{/if}</div></div>
        {#if info.pilha}
          <div class="item"><div class="ic">🗂</div><div class="txt">RAW + JPG<div class="sub">{info.pilha}</div></div></div>
        {/if}
        {#if rostosFoto.length}
          <div class="titulo-sec">Pessoas</div>
          <div class="rostos-visor">
            {#each rostosFoto as r (r.id)}
              <div class="rosto-visor">
                <button class="circulo" title={r.pessoa_id ? "Ver as fotos de " + (r.nome || "esta pessoa") : "Ainda sem pessoa"}
                        disabled={!r.pessoa_id} onclick={() => { const p = r.pessoa_id; fechar(); setTimeout(() => irPara(`pessoa/${p}`), 80); }}>
                  <img src="/api/rostos/{r.id}/imagem" alt="" /></button>
                {#if r.pessoa_id}<span class="nome-rosto">{r.nome || "Sem nome"}</span>
                {:else}
                  <select class="nome-rosto escolher-pessoa" aria-label="Quem é?" onfocus={carregarPessoas} onpointerdown={carregarPessoas}
                          onchange={(e) => escolherPessoa(r, e.currentTarget.value)}>
                    <option value="">Quem é?</option>
                    {#each listaPessoas || [] as p (p.id)}<option value={p.id}>{p.nome || `Sem nome (${p.fotos} fotos)`}</option>{/each}
                    <option value="nova">+ Pessoa nova</option>
                  </select>
                {/if}
                {#if r.pessoa_id}<button class="icone pequeno" title="Não é {r.nome || 'essa pessoa'}" onclick={() => naoEh(r)}><Icone nome="fechar" tamanho={14} /></button>{/if}
              </div>
            {/each}
          </div>
        {/if}
        {#if textoFoto}
          <div class="titulo-sec titulo-texto">Texto na foto
            <button class="icone pequeno" title="Copiar o texto" onclick={copiarTexto}><Icone nome="copiar" tamanho={16} /></button></div>
          <div class="texto-foto" title="Lido pela IA (pode ter erros)">{textoFoto}</div>
        {/if}
        {#if det.albuns && det.albuns.length}
          <div class="titulo-sec">Álbuns</div>
          <div class="item"><div class="ic">▦</div><div class="txt chips">
            {#each det.albuns as a (a.id)}<a class="chip" href="#/album/{a.id}" onclick={() => fechar()}>{a.nome}{a.serie && a.rotulo ? " · " + a.rotulo.split(" · ")[0] : ""}</a>{/each}
          </div></div>
        {/if}
        {#if tela !== "lixeira"}
          <div class="titulo-sec">Marcadores</div>
          <div class="item"><div class="ic">🏷</div><div class="txt chips" style="width:100%">
            {#each det.marcadores || [] as m (m.id)}
              <span class="chip com-x"><a href="#/marcador/{m.id}" onclick={() => fechar()}>{m.nome}</a><button title="Tirar este marcador" onclick={() => tirarMarcador(m)}>×</button></span>
            {/each}
            <form class="novo-marcador" onsubmit={(e) => { e.preventDefault(); adicionarMarcador(); }}>
              <input placeholder="+ marcador" bind:value={novoMarcador} list="lista-marcadores" />
              <datalist id="lista-marcadores">{#each todosMarcadores as m (m.id)}<option value={m.nome}></option>{/each}</datalist>
            </form>
          </div></div>
        {/if}
        <div class="titulo-sec">Onde está</div>
        {#each det.arquivos as a}
          <div class="item"><div class="ic">🖴</div><div class="txt">{a.unidade}{a.biblioteca ? " · " + a.biblioteca : ""}
            {#if a.status === "ausente"}<span class="estado erro">sumiu do HD</span>{:else if !a.conectada}<span class="estado off">HD desconectado</span>{/if}
            <div class="sub" style="user-select:text">{a.caminho}</div></div></div>
        {/each}
        {#if det.arquivos.length > 1}
          <div class="item sub" style="padding-top:0">{det.arquivos.length} cópias desta mesma foto em lugares diferentes.</div>
        {/if}
      {/if}
    </aside>
  {/if}
</div>
