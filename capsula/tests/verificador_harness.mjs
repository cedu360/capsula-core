// Roda o núcleo do verificador (o MESMO código que está no HTML) fora do navegador.
// Usado por tests/test_verificador.py.
//
//   node verificador_harness.mjs pipeline <verificador.html> <pasta_do_frontend> <no>
//   node verificador_harness.mjs canonico <verificador.html> <json>
//   node verificador_harness.mjs recursos <verificador.html> <arquivo_html>

import { readFileSync } from "node:fs";
import { join } from "node:path";

const [modo, htmlPath, arg1, arg2] = process.argv.slice(2);

function carregarNucleo(caminho) {
  const html = readFileSync(caminho, "utf-8");
  const ini = html.indexOf("// ==NUCLEO==");
  const fim = html.indexOf("// ==FIM NUCLEO==");
  if (ini < 0 || fim < 0) throw new Error("marcadores do núcleo não encontrados");
  const codigo = html.slice(ini, fim);
  return new Function(codigo + "\nreturn nucleo;")();
}

const nucleo = carregarNucleo(htmlPath);
const saida = (obj) => process.stdout.write(JSON.stringify(obj));

try {
  if (modo === "canonico") {
    saida({ ok: true, texto: nucleo.canonico(JSON.parse(arg1)) });
  } else if (modo === "interpretar") {
    saida({ ok: true, alvo: nucleo.interpretarEndereco(arg1) });
  } else if (modo === "recursos") {
    saida({ ok: true, recursos: nucleo.recursosDoIndex(readFileSync(arg1, "utf-8")) });
  } else if (modo === "guarda") {
    // executa a guarda do modo "nó de outra pessoa" com um fetch de mentira
    const passou = [];
    globalThis.window = globalThis;
    globalThis.fetch = async (u) => { passou.push(String(u)); return { ok: true }; };
    globalThis.XMLHttpRequest = function () {};
    XMLHttpRequest.prototype.open = function () {};
    XMLHttpRequest.prototype.send = function () {};
    globalThis.document = { addEventListener() {}, getElementById() { return null; } };
    new Function(nucleo.scriptDeGuarda("http://200.1.2.3:8001", false))();
    const assinado = { "X-Capsula-Assinatura": "ab", "Content-Type": "application/json" };
    const multipart = (campo) => new TextEncoder().encode(
      `--x

Content-Disposition: form-data; name="${campo}"



valor

--x--

`);
    const fdSeed = new FormData(); fdSeed.append("mnemonic", "abandon abandon");
    const casos = {
      get_simples: ["http://n/anuncios/buscar?q=", {}],
      post_assinado_sem_seed: ["http://n/posts/publicar", { method: "POST", headers: assinado, body: '{"texto":"oi"}' }],
      post_assinado_texto_citando_mnemonic: ["http://n/posts/publicar", { method: "POST", headers: assinado,
        body: JSON.stringify({ texto: '"mnemonic":"nao e seed"' }) }],
      post_assinado_passphrase_vazia_sem_seed: ["http://n/x", { method: "POST", headers: assinado, body: '{"passphrase":""}' }],
      multipart_assinado_sem_seed: ["http://n/legal/identity/register", { method: "POST", headers: assinado, body: multipart("label") }],
      post_sem_assinatura: ["http://n/posts/publicar", { method: "POST", body: '{"texto":"oi"}' }],
      post_assinado_com_seed_json: ["http://n/bid/materialize", { method: "POST", headers: assinado, body: '{"mnemonic":"abandon","bid":1}' }],
      post_assinado_com_seed_bytes: ["http://n/bid/materialize", { method: "POST", headers: assinado,
        body: new TextEncoder().encode('{"mnemonic":"abandon"}') }],
      multipart_assinado_com_seed: ["http://n/bid/upload", { method: "POST", headers: assinado, body: multipart("mnemonic") }],
      formdata_com_seed: ["http://n/bid/upload", { method: "POST", headers: assinado, body: fdSeed }],
      get_com_seed_na_url: ["http://n/fs/list?path=/&mnemonic=abandon", {}],
    };
    const r = {};
    for (const [nome, [url, init]] of Object.entries(casos)) {
      const antes = passou.length;
      try { await fetch(url, init); } catch (e) { /* bloqueado */ }
      r[nome] = passou.length > antes ? "passou" : "bloqueado";
    }
    let xhr = "passou";
    try { const x = new XMLHttpRequest(); x.open("POST", "http://n/x"); x.send("{}"); } catch (e) { xhr = "bloqueado"; }
    r.xhr_post = xhr;
    saida({ ok: true, casos: r });
  } else if (modo === "pipeline") {
    const pasta = arg1;
    const alvo = nucleo.interpretarEndereco(arg2);
    if (!alvo) throw new Error("endereço inválido");
    const no = alvo.no;
    const ler = (nome) => {
      const b = readFileSync(join(pasta, nome));
      return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);
    };
    if (!(await nucleo.suportaEd25519())) throw new Error("Node sem Ed25519 no WebCrypto");
    const m = await nucleo.verificarManifesto(new TextDecoder().decode(ler("frontend.manifest.json")));
    const index = await nucleo.conferirArquivo(m, "index.html", ler("index.html"));
    const rec = nucleo.recursosDoIndex(index);
    const textos = {};
    for (const c of [...rec.estilos, ...rec.scripts]) textos[c] = await nucleo.conferirArquivo(m, c, ler(c));
    const local = nucleo.ehLocal(no);
    const pagina = nucleo.montarPagina(index, textos, no, local, alvo.assinar);
    saida({ ok: true, local, recursos: rec, pagina, hash: m.hash_do_conjunto });
  } else {
    throw new Error("modo desconhecido: " + modo);
  }
} catch (e) {
  saida({ ok: false, erro: String(e && e.message || e) });
}
