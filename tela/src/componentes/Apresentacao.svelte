<script>
  // Apresentação de slides: uma foto por vez, em tela cheia, com transição suave e um zoom lento.
  import { onDestroy, onMount } from "svelte";
  import Icone from "./Icone.svelte";
  import { app } from "../lib/estado.svelte.js";
  import { Prefs } from "../lib/util.js";
  import { criarTrilha, VOLUME_PADRAO } from "../lib/musica.js";

  const dados = app.apresentacao;
  // Vídeos curtos entram (sem som, até 15 s); vídeos longos ficam de fora.
  const itens = dados.itens.filter((it) => !it[1] || !it[4] || it[4] <= 60000);
  const VELOCIDADES = [3, 5, 8, 12];
  let i = $state(0);
  let pausado = $state(false);
  let segundos = $state(Prefs.ler("slides.segundos", 5));
  // Vídeos tocam com som (ele entra devagar enquanto a música de fundo abaixa).
  let comSom = $state(Prefs.ler("slides.somVideo", true));
  let volume = $state(Prefs.ler("slides.volume", VOLUME_PADRAO));
  let musica = $state(Prefs.ler("slides.musica", true));
  const trilha = criarTrilha(dados.chave);
  let controles = $state(true);
  let abertura = $state(!!dados.titulo);
  let palco, raiz, timer, calma, atual = null, vez = 0, toqueX = null;

  const url = (id) => `/api/midias/${id}/miniatura?tamanho=p`;

  function preCarregar(n) {
    const it = itens[n];
    if (it && !it[1]) new Image().src = url(it[0]);
  }

  function mostrar(n) {
    clearTimeout(timer);
    if (!itens.length) return fechar();
    i = (n + itens.length) % itens.length;
    const minha = ++vez;
    const it = itens[i];
    const slide = document.createElement("div");
    slide.className = "slide";
    let midia;
    if (it[1]) {
      midia = document.createElement("video");
      midia.muted = !comSom; midia.volume = 0; midia.autoplay = true; midia.playsInline = true;
      // Se o navegador não deixar tocar com som, toca sem som (melhor que não tocar).
      midia.addEventListener("loadeddata", () => midia.play().catch(() => { midia.muted = true; midia.play().catch(() => {}); }), { once: true });
      midia.addEventListener("playing", () => { if (minha === vez && comSom) somDoVideo(midia, 1, 2500); }, { once: true });
      midia.poster = `/api/midias/${it[0]}/miniatura`;
      midia.src = `/api/midias/${it[0]}/video`;
      midia.onerror = () => { if (minha === vez) seguir(); };
      midia.onended = () => { if (minha === vez && !pausado) seguir(); };
    } else {
      midia = document.createElement("img");
      midia.alt = "";
      midia.src = url(it[0]);
      // Zoom lento ("Ken Burns"): cada foto aproxima a partir de um canto diferente.
      const origens = ["30% 30%", "70% 30%", "50% 50%", "30% 70%", "70% 70%"];
      midia.style.setProperty("--origem", origens[i % origens.length]);
      midia.style.setProperty("--tempo", `${segundos + 1.5}s`);
    }
    slide.appendChild(midia);
    palco.appendChild(slide);
    const entrar = () => {
      if (minha !== vez) { slide.remove(); return; }
      requestAnimationFrame(() => slide.classList.add("ativo"));
      const anterior = atual;
      atual = slide;
      // Vídeo com som: a música abaixa devagar enquanto ele toca; saiu do vídeo, ela volta.
      trilha.abafar(!!it[1] && comSom);
      const videoAnterior = anterior && anterior.querySelector("video");
      if (videoAnterior) somDoVideo(videoAnterior, 0, 800);
      if (anterior) { anterior.classList.remove("ativo"); setTimeout(() => anterior.remove(), 1300); }
      preCarregar(i + 1);
      agendar();
    };
    if (it[1]) midia.addEventListener("loadeddata", entrar, { once: true });
    else if (midia.complete) entrar();
    else { midia.onload = entrar; midia.onerror = () => { if (minha === vez) seguir(); }; }
  }

  function agendar() {
    clearTimeout(timer);
    if (pausado) return;
    const it = itens[i];
    const ms = it[1] ? Math.min(15000, it[4] || 15000) : segundos * 1000;
    timer = setTimeout(seguir, ms);
  }
  function seguir() { mostrar(i + 1); }
  function voltar() { mostrar(i - 1); }
  function alternar() {
    pausado = !pausado;
    const v = atual && atual.querySelector("video");
    if (v) { if (pausado) v.pause(); else v.play().catch(() => {}); }
    if (atual) atual.classList.toggle("parado", pausado);
    trilha.pausar(pausado);
    agendar();
  }
  function mudarVelocidade() {
    segundos = VELOCIDADES[(VELOCIDADES.indexOf(segundos) + 1) % VELOCIDADES.length];
    Prefs.gravar("slides.segundos", segundos);
    agendar();
  }
  // Sobe/desce o som de um vídeo aos poucos (em "ms" milissegundos).
  function somDoVideo(v, para, ms) {
    clearInterval(v._rampa);
    if (para > 0) v.muted = false;
    const de = v.volume, inicio = performance.now();
    v._rampa = setInterval(() => {
      const p = Math.min(1, (performance.now() - inicio) / ms);
      try { v.volume = Math.max(0, Math.min(1, de + (para - de) * p)); } catch { /* vídeo já saiu */ }
      if (p >= 1) { clearInterval(v._rampa); if (para === 0) v.muted = true; }
    }, 40);
  }
  function som() {
    comSom = !comSom;
    Prefs.gravar("slides.somVideo", comSom);
    const v = atual && atual.querySelector("video");
    if (v) somDoVideo(v, comSom ? 1 : 0, comSom ? 1500 : 400);
    trilha.abafar(!!v && comSom);
  }
  function mudarVolume(e) {
    volume = +e.currentTarget.value;
    trilha.volume(volume);
  }
  function alternarMusica() {
    musica = !musica;
    Prefs.gravar("slides.musica", musica);
    trilha.ligar(musica);
  }
  // Clique na foto: lado esquerdo volta, lado direito avança, meio pausa. Arrastar para o lado também troca.
  function clicarPalco(e) {
    const x = e.clientX / window.innerWidth;
    if (x < 0.3) voltar();
    else if (x > 0.7) seguir();
    else alternar();
    acordar();
  }
  function tocar(e) { if (e.pointerType !== "mouse") toqueX = e.clientX; }
  function soltar(e) {
    if (toqueX === null) return;
    const dx = e.clientX - toqueX;
    toqueX = null;
    if (Math.abs(dx) > 60) { e.preventDefault(); dx < 0 ? seguir() : voltar(); }
  }
  function telaCheia() {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else raiz.requestFullscreen().catch(() => {});
  }
  function fechar() {
    clearTimeout(timer);
    trilha.parar();
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    app.apresentacao = null;
  }
  function acordar() {
    controles = true;
    clearTimeout(calma);
    calma = setTimeout(() => (controles = false), 3500);
  }
  function tecla(e) {
    const k = e.key;
    if (k === "Escape") { e.preventDefault(); fechar(); }
    else if (k === " ") { e.preventDefault(); alternar(); }
    else if (k === "ArrowRight") seguir();
    else if (k === "ArrowLeft") voltar();
    else if (k === "f" || k === "F" || k === "Enter") telaCheia();
    else if (k === "m" || k === "M") alternarMusica();
    else return;
    e.stopPropagation();
    acordar();
  }

  onMount(() => {
    window.addEventListener("keydown", tecla, true);
    mostrar(0);
    acordar();
    if (musica) trilha.ligar(true);
    if (abertura) setTimeout(() => (abertura = false), 3200);
  });
  onDestroy(() => { trilha.parar(); clearTimeout(timer); clearTimeout(calma); window.removeEventListener("keydown", tecla, true); });
</script>

<div class="apresentacao" class:calma={!controles} bind:this={raiz} onmousemove={acordar} role="presentation">
  <div class="palco" bind:this={palco} onclick={clicarPalco} onpointerdown={tocar} onpointerup={soltar} role="presentation"></div>
  <button class="lado-slides esq" title="Anterior (←)" onclick={() => { voltar(); acordar(); }}><Icone nome="anterior" tamanho={36} /></button>
  <button class="lado-slides dir" title="Próxima (→)" onclick={() => { seguir(); acordar(); }}><Icone nome="proxima" tamanho={36} /></button>
  <div class="barra-slides"><div style="width:{itens.length ? ((i + 1) / itens.length) * 100 : 0}%"></div></div>
  {#if abertura}
    <div class="abertura"><h1>{dados.titulo}</h1>{#if dados.subtitulo}<p>{dados.subtitulo}</p>{/if}</div>
  {/if}
  {#if pausado}<div class="pausa-slides"><Icone nome="pausa" tamanho={42} /></div>{/if}
  <div class="controles-slides">
    <button class="icone" title="Anterior (←)" onclick={voltar}><Icone nome="anterior" tamanho={28} /></button>
    <button class="icone grande" title="Pausar / continuar (Espaço)" onclick={alternar}><Icone nome={pausado ? "play" : "pausa"} tamanho={30} /></button>
    <button class="icone" title="Próxima (→)" onclick={seguir}><Icone nome="proxima" tamanho={28} /></button>
    <span class="contador-slides">{i + 1} / {itens.length}</span>
    <button class="btn-velocidade" title="Tempo de cada foto" onclick={mudarVelocidade}>{segundos} s</button>
    {#if itens.some((x) => x[1])}<button class="icone" title={comSom ? "Vídeos com som (clique para tirar)" : "Vídeos sem som (clique para ligar)"} onclick={som}><Icone nome={comSom ? "volume" : "mudo"} /></button>{/if}
    <button class="icone" class:desligado={!musica} title={musica ? "Desligar a música (M)" : "Ligar a música (M)"} onclick={alternarMusica}><Icone nome={musica ? "musica" : "semMusica"} /></button>
    {#if musica}<input class="volume-slides" type="range" min="5" max="100" step="5" value={volume} oninput={mudarVolume}
      title="Volume da música: {volume}" aria-label="Volume da música" />{/if}
    <button class="icone" title="Tela cheia (F)" onclick={telaCheia}><Icone nome="telaCheia" /></button>
    <button class="icone" title="Sair (Esc)" onclick={fechar}><Icone nome="fechar" /></button>
  </div>
</div>
