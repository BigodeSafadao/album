<script>
  // "Adicionar fotos" do álbum: a linha do tempo inteira, onde clicar seleciona.
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { post } from "../lib/api.js";
  import { app, avisar, dadosMudaram } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  const alvo = app.escolhendo;
  let n = $state(0);
  async function adicionar() {
    const ids = app.grade ? app.grade.ids() : [];
    if (!ids.length) return;
    const r = await post(`/api/albuns/${alvo.albumId}/adicionar`, { ids });
    app.escolhendo = null;
    dadosMudaram();
    avisar(`${numero(r.adicionadas)} adicionada(s) ao álbum`);
  }
  function tecla(e) { if (e.key === "Escape" && !app.dialogo) { app.escolhendo = null; e.preventDefault(); } }
</script>

<svelte:window onkeydown={tecla} />
<div class="escolher">
  <div class="barra-escolha">
    <button class="icone" title="Cancelar (Esc)" onclick={() => (app.escolhendo = null)}><Icone nome="fechar" /></button>
    <span style="font-size:17px">{n ? `${numero(n)} selecionada(s)` : `Escolha as fotos para "${alvo.nome}"`}</span>
    <span style="flex:1"></span>
    <button class="btn" disabled={!n} onclick={adicionar}>Adicionar</button>
  </div>
  <div class="area-escolha">
    <Grade fonte="fotos" modoEscolha={true} ativa={true} aoSelecao={(x) => (n = x)} />
  </div>
</div>
