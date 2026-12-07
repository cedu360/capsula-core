// Confere frontend/chaves.js (o MESMO arquivo que o navegador carrega) contra
// tests/vetores_triade_rede.json: endereço, centro, endereço antigo e a assinatura byte a byte.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { createHash } from "node:crypto";

const aqui = dirname(fileURLToPath(import.meta.url));
new Function(readFileSync(join(aqui, "..", "capsula", "frontend", "chaves.js"), "utf-8"))();
const K = globalThis.CapsulaChaves;
const { casos } = JSON.parse(readFileSync(join(aqui, "vetores_triade_rede.json"), "utf-8"));
const erros = [];
for (const c of casos) {
  const t = await K.abrir(c.palavras, c.senha_extra), a = await K.abrirComum(c.palavras, c.senha_extra);
  const msg = Buffer.from(c.mensagem_hex, "hex");
  const seed = await K._interno.seedDe(c.palavras, c.senha_extra);
  const s = Buffer.from(await (await K._interno.triadeDaSeed(seed)).assinar(msg));
  const sHex = s.toString("hex");
  const confere = {
    seed: Buffer.from(seed).toString("hex") === c.seed, centro: t.chavePublica === c.centro, endereco: t.endereco === c.endereco, tipo: t.tipo === "triade",
    antigo: a.endereco === c.endereco_antigo && a.chavePublica === c.chave_antiga,
    tamanho: s.length === c.assinatura_tamanho, cabecalho: sHex.slice(0, 8) === c.assinatura_cabecalho,
    sha256: createHash("sha256").update(s).digest("hex") === c.assinatura_sha256,
    confereTriade: await K.conferirAssinatura(c.centro, msg, sHex),
    recusaOutraMensagem: !(await K.conferirAssinatura(c.centro, Buffer.concat([msg, Buffer.from("!")]), sHex)),
    recusaOutroCentro: !(await K.conferirAssinatura(c.chave_antiga, msg, sHex)),
  };
  for (const [k, ok] of Object.entries(confere)) if (!ok) erros.push(c.endereco + ": " + k);
}
process.stdout.write(JSON.stringify({ casos: casos.length, erros }));
