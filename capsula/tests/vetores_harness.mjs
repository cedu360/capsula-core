// Refaz no JavaScript (frontend/chaves.js) as assinaturas de tests/vetores_assinatura.json.
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const aqui = dirname(fileURLToPath(import.meta.url));
new Function(readFileSync(join(aqui, "..", "capsula", "frontend", "chaves.js"), "utf-8"))();
const I = globalThis.CapsulaChaves._interno;
const v = JSON.parse(readFileSync(join(aqui, "vetores_assinatura.json"), "utf-8"));
const hex = (b) => Buffer.from(b).toString("hex");
const de = (h) => new Uint8Array(Buffer.from(h, "hex"));
const erros = [];
if (I.NIVEL_PADRAO.nome !== v.nivel_da_rede) erros.push("nível da rede: " + I.NIVEL_PADRAO.nome);
for (const x of v.niveis) {
  const nv = I.NIVEIS[x.nome];
  if (!nv || hex(nv.cabecalho) !== x.cabecalho || nv.tamanho !== x.tamanho_da_assinatura) erros.push("nível " + x.nome);
}
for (const m of v.mistura) if (hex(I.shake256(de(m.entrada), undefined, m.saida)) !== m.shake256) erros.push("mistura " + m.entrada.length);
let n = 0;
for (const k of v.chaves) {
  const c = new I.ChaveCapsula(de(k.semente), I.NIVEIS[k.nivel]);
  if (hex(c.publica) !== k.publica) erros.push("publica " + k.nivel + " " + k.semente.slice(0, 8));
  for (const a of k.assinaturas) {
    const s = n % 2 ? c.assinar(de(a.mensagem)) : await c.assinarAosPoucos(de(a.mensagem));
    const onde = k.nivel + " " + k.semente.slice(0, 4) + " " + a.mensagem.slice(0, 8);
    if (createHash("sha256").update(s).digest("hex") !== a.sha256_da_assinatura) erros.push("assinatura " + onde);
    if (a.assinatura && hex(s) !== a.assinatura) erros.push("bytes " + onde);
    if (!I.conferirCapsula(c.publica, de(a.mensagem), s)) erros.push("conferir " + onde);
    const ruim = s.slice(); ruim[ruim.length >> 1] ^= 1;
    if (I.conferirCapsula(c.publica, de(a.mensagem), ruim)) erros.push("aceitou estragada " + onde);
    n++;
  }
}
process.stdout.write(JSON.stringify({ assinaturas: n, erros }));
