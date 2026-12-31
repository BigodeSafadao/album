<script>
  import { ICONES } from "../lib/icones.js";
  let { nome, tamanho = 24 } = $props();
</script>

<svg class="ic-svg" width={tamanho} height={tamanho} viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d={ICONES[nome]} /></svg>
