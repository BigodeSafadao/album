<script>
  // Fileira de pessoas que rola de lado: setas nas pontas (aparecem com o mouse), as pontas se apagam aos poucos
  // e a rodinha do mouse rola de lado. Cada pessoa tem um × para tirar da lista.
  import { onDestroy, onMount } from "svelte";
  import Icone from "./Icone.svelte";
  import { removerPessoa } from "../lib/pessoas.js";

  let { pessoas = [], aoMudar = () => {} } = $props();
  let trilho, noInicio = $state(true), noFim = $state(true);
  function medir() {
    if (!trilho) return;
    noInicio = trilho.scrollLeft <= 2;
    noFim = trilho.scrollLeft + trilho.clientWidth >= trilho.scrollWidth - 2;
  }
  function andar(lado) { trilho.scrollBy({ left: lado * trilho.clientWidth * 0.8, behavior: "smooth" }); }
  function roda(e) {
    if (Math.abs(e.deltaY) > Math.abs(e.deltaX) && !(noInicio && noFim)) {
      if ((e.deltaY < 0 && noInicio) || (e.deltaY > 0 && noFim)) return;   // no fim: deixa a página rolar
      e.preventDefault();
      trilho.scrollBy({ left: e.deltaY * 1.5 });
    }
  }
  let obs;
  onMount(() => { obs = new ResizeObserver(medir); obs.observe(trilho); medir(); });
  onDestroy(() => obs && obs.disconnect());
  $effect(() => { pessoas; queueMicrotask(medir); });
</script>

<div class="fileira" class:sombra-esq={!noInicio} class:sombra-dir={!noFim}>
  {#if !noInicio}<button class="seta-fileira esq" title="Anteriores" onclick={() => andar(-1)}><Icone nome="anterior" tamanho={22} /></button>{/if}
  <div class="trilho" bind:this={trilho} onscroll={medir} onwheel={roda}>
    {#each pessoas as p (p.id)}
      <div class="cartao-pessoa">
        <a class="circulo-grande" href="#/pessoa/{p.id}" title={p.nome || "Dar um nome"}>{#if p.capa}<img src="/api/rostos/{p.capa}/imagem" alt="" loading="lazy" />{/if}</a>
        <button class="tirar-pessoa" title="Remover da lista (não conheço)" aria-label="Remover {p.nome || 'pessoa'} da lista"
                onclick={() => removerPessoa(p, aoMudar)}><Icone nome="fechar" tamanho={14} /></button>
        <a class="nome-pessoa" href="#/pessoa/{p.id}"><b>{p.nome || "Sem nome"}</b></a>
      </div>
    {/each}
  </div>
  {#if !noFim}<button class="seta-fileira dir" title="Próximas" onclick={() => andar(1)}><Icone nome="proxima" tamanho={22} /></button>{/if}
</div>
