<script>
  // Receber do celular pela internet: a base pronta, toda desligada até você ligar.
  import { onDestroy } from "svelte";
  import qrcode from "qrcode-generator";
  import Icone from "../componentes/Icone.svelte";
  import { apagar, api, patch, post, put } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { numero, tamanho } from "../lib/util.js";

  let s = $state(null), nome = $state(""), novo = $state(null), endereco = $state(""), ocupado = $state(false), form = $state(null);
  const ler = () => api("/api/recepcao").then((r) => (s = r)).catch((e) => avisar(e.message));
  ler();
  const relogio = setInterval(() => { if (s && (s.ligada || s.conectores.some((c) => c.ligado)) && !form) ler(); }, 5000);
  onDestroy(() => clearInterval(relogio));

  async function fazer(f) { ocupado = true; try { const r = await f(); if (r && r.tipos) s = r; return r; } catch (e) { avisar(e.message, { ms: 7000 }); } finally { ocupado = false; } }
  const mudar = (c) => fazer(() => patch("/api/recepcao", c));
  const bases = $derived(s ? (s.alcance === "rede" ? s.enderecos : []).map((ip) => `http://${ip}:${s.porta}`) : []);
  const base = $derived((endereco.trim() || bases[0] || "").replace(/\/+$/, ""));
  const ligacao = $derived(novo && base ? `${base}/#chave=${novo.chave}` : "");
  const qr = $derived.by(() => { if (!ligacao) return ""; const q = qrcode(0, "M"); q.addData(ligacao); q.make(); return q.createSvgTag({ cellSize: 5, margin: 12, scalable: true }); });
  async function criar(e) {
    e.preventDefault();
    const r = await fazer(() => post("/api/recepcao/aparelhos", { nome }));
    if (r) { novo = r; nome = ""; ler(); }
  }
  function tirar(a) {
    app.dialogo = { tipo: "confirmar", titulo: `Remover “${a.nome}”?`, texto: "A chave dele para de funcionar na hora. As fotos que já chegaram continuam no álbum.", botao: "Remover",
      perigo: true, aoConfirmar: async () => { s = await apagar(`/api/recepcao/aparelhos/${a.id}`); if (novo && novo.id === a.id) novo = null; } };
  }
  const copiar = (t) => navigator.clipboard.writeText(t).then(() => avisar("Copiado")).catch(() => avisar("Não deu para copiar"));
  const abrirForm = (tipo, c) => (form = { tipo, id: c ? c.id : null, dados: { ...(c ? c.dados : {}) }, ligado: c ? c.ligado : true });
  async function guardar(e) {
    e.preventDefault();
    const c = { tipo: form.tipo, dados: form.dados, ligado: form.ligado };
    const r = await fazer(() => (form.id ? put(`/api/recepcao/conectores/${form.id}`, c) : post("/api/recepcao/conectores", c)));
    if (r) { form = null; avisar(c.ligado ? "Ligado" : "Guardado (desligado)"); }
  }
  const tipoDe = (t) => s.tipos.find((x) => x.tipo === t);
  async function recolher() {
    const r = await fazer(() => post("/api/recepcao/recolher"));
    if (r) { dadosMudaram(); avisar(r.novos ? `${numero(r.novos)} novas` : r.erros ? "Algo não veio: veja abaixo" : "Nada novo"); }
  }
  const CAMINHOS = [
    ["Tailscale", "Rede privada entre o celular e o PC, sem abrir nada para a internet. Instala o aplicativo nos dois. É o mais seguro e simples.", "Alcance “Rede de casa e Tailscale”", "PC ligado"],
    ["Cloudflare Tunnel", "Um endereço seu na internet, com https, sem instalar nada no celular. Precisa de um domínio próprio. Pedidos acima de 100 MB são cortados, e a página do app já manda em pedaços de 8 MB.", "Alcance “Só este PC”", "PC ligado"],
    ["Mini servidor do Álbum", "Um computador pequeno sempre ligado recebe, e o PC busca depois. Os arquivos estão na pasta mini-servidor do app.", "Adicionar caminho → Mini servidor", "PC pode ficar desligado"],
    ["Pasta sincronizada", "OneDrive, iCloud, Google Drive, Dropbox ou Syncthing trazem as fotos para uma pasta do PC, e o app recolhe.", "Adicionar caminho → Pasta sincronizada", "PC pode ficar desligado"],
    ["Nextcloud, NAS", "Qualquer servidor que fale WebDAV.", "Adicionar caminho → WebDAV", "PC pode ficar desligado"],
  ];
  const JEITOS = [
    ["Navegador", "Abra o endereço no celular (ou leia o QR), escolha as fotos e pronto. Não instala nada."],
    ["PhotoSync, FolderSync e parecidos", "Envio automático. Escolha “WebDAV”, endereço terminando em /dav, qualquer usuário e a chave como senha."],
    ["Atalho do iPhone", "“Obter conteúdo de URL”, método POST, para …/v1/foto, com Authorization: Bearer e a chave, X-Nome com o nome do arquivo, e o corpo “Arquivo”."],
  ];
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <button class="btn sec com-icone" onclick={() => ir("ferramentas")}><Icone nome="voltar" tamanho={18} />Ferramentas</button>
  <h1 style="margin-top:14px">Receber pela internet</h1>
  <p class="sub">A base para o celular mandar as fotos sem cabo. {#if s && (s.ligada || s.conectores.some((c) => c.ligado))}<b>Está ligada.</b>{:else}<b>Está desligada</b>: nada entra nem sai enquanto você não ligar um dos caminhos abaixo.{/if}</p>
  {#if s}
    <div class="cartao ia-cartao">
      <label class="linha-ia"><input type="checkbox" checked={s.ligada} disabled={ocupado} onchange={(e) => mudar({ ligada: e.currentTarget.checked })} />
        <div><b>Receber direto neste PC</b> {#if s.no_ar}<span class="etiq">no ar, porta {s.porta}</span>{/if}
          <div class="meta">O celular só consegue enviar. Por esta porta não dá para ver nem baixar nada do álbum.</div></div></label>
      {#if s.erro}<p class="meta erro">{s.erro}</p>{/if}
      <div class="linha-campos" style="margin-top:10px">
        <label>Alcance<select class="campo" value={s.alcance} disabled={ocupado} onchange={(e) => mudar({ alcance: e.currentTarget.value })}>
          <option value="pc">Só este PC (para um túnel)</option><option value="rede">Rede de casa e Tailscale</option></select></label>
        <label>Porta<input class="campo" type="number" min="1024" max="65535" value={s.porta} disabled={ocupado} onchange={(e) => mudar({ porta: +e.currentTarget.value })} /></label>
      </div>
      {#if s.ligada && s.alcance === "rede"}<p class="meta">O Windows pode perguntar se permite o acesso: marque só “Redes privadas”. Endereços: {bases.join(", ") || "nenhum encontrado"}</p>{/if}
      <h3>Aparelhos</h3>
      {#each s.aparelhos as a (a.id)}
        <div class="linha-diario"><Icone nome="celular" tamanho={20} /><div style="flex:1"><b>{a.nome}</b> <span class="meta">{numero(a.enviados)} enviadas · {a.visto ? "visto em " + new Date(a.visto * 1000).toLocaleString("pt-BR") : "ainda não conectou"}</span></div>
          <button class="btn sec pequeno" onclick={() => tirar(a)}>Remover</button></div>
      {:else}<p class="meta">Nenhum. Cada celular tem a sua chave, e dá para cortar um sem mexer nos outros.</p>{/each}
      <form style="display:flex;gap:8px;margin-top:8px" onsubmit={criar}><input class="campo" placeholder="Nome (ex.: iPhone do Wesley)" maxlength="40" bind:value={nome} />
        <button class="btn" style="flex:none" disabled={!nome.trim() || ocupado}>Criar chave</button></form>
      {#if novo}
        <div class="chave-nova">
          <div style="flex:1;min-width:0"><b>Chave de {novo.nome}</b> <span class="meta">aparece só agora</span>
            <div class="chave">{novo.chave}</div><button class="btn sec pequeno" onclick={() => copiar(novo.chave)}>Copiar a chave</button>
            <label class="meta" style="display:block;margin-top:12px">Endereço que o celular vai abrir<input class="campo" placeholder={bases[0] || "https://fotos.seudominio.com"} bind:value={endereco} /></label>
            {#if ligacao}<button class="btn sec pequeno" style="margin-top:8px" onclick={() => copiar(ligacao)}>Copiar o link</button>{/if}</div>
          {#if qr}<div class="qr" title="Aponte a câmera do celular">{@html qr}</div>{/if}
        </div>
      {/if}
      {#if s.caixa && (s.caixa.esperando || s.caixa.pela_metade)}<p class="meta">Na caixa: {numero(s.caixa.esperando)} para guardar ({tamanho(s.caixa.bytes)}){s.caixa.pela_metade ? ` · ${numero(s.caixa.pela_metade)} chegando` : ""}</p>{/if}
      <p class="meta">As fotos vão para <b>{s.destino}</b>, separadas por aparelho, ano e mês. Repetidas não entram de novo.</p>
    </div>

    <div class="cartao ia-cartao" style="margin-top:16px">
      <h3 style="margin-top:0">Buscar em outro lugar</h3>
      {#each s.conectores as c (c.id)}
        <div class="linha-diario"><div style="flex:1;min-width:0"><b>{c.nome}</b> <span class="etiq">{c.ligado ? "ligado" : "desligado"}</span>
          <div class="meta">{c.dados.endereco || c.dados.pasta || ""}{#if c.ultima} · {c.ultima.erro || `${numero(c.ultima.novos)} novas na última vez`}{/if}</div></div>
          <button class="btn sec pequeno" onclick={() => abrirForm(c.tipo, c)}>Mudar</button>
          <button class="btn sec pequeno" disabled={ocupado} onclick={async () => { const r = await fazer(() => post(`/api/recepcao/conectores/${c.id}/testar`)); if (r) avisar("Funciona: " + r.texto); }}>Testar</button>
          <button class="btn sec pequeno" disabled={ocupado} onclick={() => fazer(() => apagar(`/api/recepcao/conectores/${c.id}`))}>Remover</button></div>
      {:else}<p class="meta">Nenhum caminho ainda.</p>{/each}
      {#if form}
        {@const t = tipoDe(form.tipo)}
        <form class="form-conector" onsubmit={guardar}><b>{t.nome}</b><p class="meta">{t.explica}</p>
          {#each t.campos as f (f.id)}<label>{f.nome}<input class="campo" type={f.segredo ? "password" : "text"} autocomplete="off" placeholder={form.id && f.segredo ? "(continua a mesma)" : f.dica || ""} bind:value={form.dados[f.id]} /></label>{/each}
          <label class="marcar-opcao"><input type="checkbox" bind:checked={form.ligado} /> Ligar (testa antes)</label>
          <div class="acoes"><button type="button" class="btn sec" onclick={() => (form = null)}>Cancelar</button><button class="btn" disabled={ocupado}>{ocupado ? "Testando…" : "Guardar"}</button></div></form>
      {:else}
        <div class="chips-filtro">{#each s.tipos as t (t.tipo)}<button onclick={() => abrirForm(t.tipo)}>+ {t.nome}</button>{/each}</div>
      {/if}
      {#if s.ligada || s.conectores.some((c) => c.ligado)}<button class="btn sec" disabled={ocupado} onclick={recolher}>Buscar agora</button>{/if}
    </div>

    <div class="cartao ia-cartao" style="margin-top:16px">
      <h3 style="margin-top:0">Os caminhos possíveis</h3>
      <div class="rolar-tabela"><table class="tabela-caminhos"><thead><tr><th>Caminho</th><th>Como é</th><th>No app</th><th>PC</th></tr></thead>
        <tbody>{#each CAMINHOS as [n, d, o, p]}<tr><td><b>{n}</b></td><td>{d}</td><td>{o}</td><td>{p}</td></tr>{/each}</tbody></table></div>
      <h3>Como o celular envia</h3>
      {#each JEITOS as [n, d]}<p class="meta"><b>{n}.</b> {d}</p>{/each}
      <p class="meta">Não abra a porta no roteador: sem https, o app recusa o que vem da internet.</p>
    </div>
  {/if}
</div>
