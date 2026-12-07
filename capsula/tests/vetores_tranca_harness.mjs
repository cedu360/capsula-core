// Refaz no JavaScript (frontend/chaves.js) as contas de tests/vetores_tranca.json.
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const aqui = dirname(fileURLToPath(import.meta.url));
new Function(readFileSync(join(aqui, "..", "capsula", "frontend", "chaves.js"), "utf-8"))();
const K = globalThis.CapsulaChaves, T = K._interno.tranca;
const v = JSON.parse(readFileSync(join(aqui, "vetores_tranca.json"), "utf-8"));
const hex = (b) => Buffer.from(b).toString("hex");
const de = (h) => new Uint8Array(Buffer.from(h, "hex"));
const sha = (b) => createHash("sha256").update(b).digest("hex");
const erros = [];

for (const m of v.mistura) {
  const partes = m.partes.map(de), total = partes.reduce((n, p) => n + p.length, 0) + partes.length - 1;
  const junto = new Uint8Array(total); let pos = 0;
  partes.forEach((p, i) => { if (i) junto[pos++] = 124; junto.set(p, pos); pos += p.length; });
  if (hex(K._interno.shakeLongo(junto, m.saida)) !== m.shake256) erros.push("mistura de " + m.saida);
}
let chaves = 0;
for (const k of v.chaves) {
  const c = T.daSemente(de(k.semente)), onde = k.semente.slice(0, 8);
  if (sha(c.publica) !== k.sha256_da_publica) erros.push("publica " + onde);
  if (k.publica && hex(c.publica) !== k.publica) erros.push("bytes da publica " + onde);
  if (hex(T.digital(c.publica)) !== k.digital) erros.push("digital " + onde);
  if (hex(c.recusa) !== k.recusa) erros.push("recusa " + onde);
  const r = T.tranca(c.publica, de(k.mu));
  if (sha(r.pacote) !== k.sha256_do_pacote) erros.push("pacote " + onde);
  if (k.pacote && hex(r.pacote) !== k.pacote) erros.push("bytes do pacote " + onde);
  if (hex(r.segredo) !== k.segredo) erros.push("segredo " + onde);
  if (hex(T.abre(c, r.pacote)) !== k.segredo) erros.push("abrir " + onde);
  const mexido = r.pacote.slice(); mexido[77] ^= 4;
  if (hex(T.abre(c, mexido)) !== k.segredo_do_pacote_mexido_no_byte_77) erros.push("pacote mexido " + onde);
  chaves++;
}
for (const e of v.epocas) {
  if ("horario_unix" in e) { if (T.epocaDe(e.horario_unix) !== e.epoca) erros.push("época de " + e.horario_unix); }
  else if (hex(T.sementeDaEpoca(de(e.semente), e.epoca)) !== e.semente_da_epoca) erros.push("semente da época " + e.epoca);
}
for (const w of v.carteiras) {
  const c = await K.abrirComum(w.frase, w.senha_extra);
  if (c.endereco !== w.endereco) erros.push("endereço " + w.endereco);
  if (sha(de(c.chatPublicaDaEpoca(w.epoca))) !== w.sha256_da_publica_da_epoca) erros.push("chave de chat " + w.endereco);
}
const m = v.mensagem, bob = await K.abrirComum(m.frase_de_quem_recebe, "");
const aberta = await bob.decifrar({ from_address: m.de, timestamp: m.timestamp, encrypted: m.encrypted });
if (aberta.texto !== m.texto) erros.push("mensagem do vetor não abriu");
process.stdout.write(JSON.stringify({ chaves, erros }));
