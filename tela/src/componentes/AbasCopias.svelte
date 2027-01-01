<script>
  // As três abas de Cópias: idênticas no mesmo HD, idênticas em HDs diferentes e quase iguais (outro tamanho).
  import { api } from "../lib/api.js";
  import { ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let { ativa, resumo = null, iguais = null, aoTrocar = null } = $props();
  let r = $state(null), q = $state(null);
  $effect(() => { if (resumo) r = resumo; else api("/api/copias/resumo").then((x) => (r = x)).catch(() => {}); });
  $effect(() => { if (iguais !== null) q = iguais; else api("/api/iguais/resumo").then((x) => (q = x.grupos)).catch(() => {}); });
  const trocar = (t) => (aoTrocar ? aoTrocar(t) : ir(t === "hds_diferentes" ? "copias/0/hds" : "copias"));
</script>

<div class="abas" style="padding:0 0 16px">
  <button class:ativa={ativa === "mesmo_hd"} onclick={() => trocar("mesmo_hd")}>No mesmo HD{r ? ` (${numero(r.mesmo_hd.grupos)})` : ""}</button>
  <button class:ativa={ativa === "hds_diferentes"} onclick={() => trocar("hds_diferentes")}>Em HDs diferentes{r ? ` (${numero(r.hds_diferentes.grupos)})` : ""}</button>
  <button class:ativa={ativa === "iguais"} onclick={() => ativa !== "iguais" && ir("iguais")}>Quase iguais{q !== null ? ` (${numero(q)})` : ""}</button>
</div>
