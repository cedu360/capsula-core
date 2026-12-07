// Roda frontend/chaves.js (o MESMO arquivo que o navegador carrega) no Node.
// Recebe um roteiro JSON no stdin e devolve os resultados. Usado por
// tests/test_chaves_navegador.py para conferir que JS e Python batem byte a byte.

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const aqui = dirname(fileURLToPath(import.meta.url));
new Function(readFileSync(join(aqui, "..", "capsula", "frontend", "chaves.js"), "utf-8"))();
const K = globalThis.CapsulaChaves;
// A carteira do site é a tríade (K.abrir). Os testes de sempre conferem a carteira comum
// contra o Python; um passo com "triade": true abre a carteira como o site abre.
const abrir = (frase, senha, p) => (p && p.triade ? K.abrir(frase, senha) : K.abrirComum(frase, senha));

const roteiro = JSON.parse(readFileSync(0, "utf-8"));
const saida = [];

for (const passo of roteiro) {
  try {
    const r = await executar(passo);
    saida.push({ ok: true, ...r });
  } catch (e) {
    saida.push({ ok: false, erro: String((e && e.message) || e) });
  }
}
process.stdout.write(JSON.stringify(saida));

async function executar(p) {
  switch (p.op) {
    case "abrir": {
      const c = await abrir(p.frase, p.senha || "", p);
      return { endereco: c.endereco, fingerprint: c.fingerprint, chave: c.chavePublica,
               chat: p.epoca === undefined ? undefined : c.chatPublicaDaEpoca(p.epoca) };
    }
    case "validar":
      return { valida: await K.validar(p.frase) };
    case "gerar":
      return { frase: await K.gerar() };
    case "seed":
      return { seed: Buffer.from(await K._interno.seedDe(p.frase, p.senha || "")).toString("hex") };
    case "pedido": {
      const c = await abrir(p.frase, "", p);
      const r = await c.pedido(p.metodo, p.caminho, new TextEncoder().encode(p.corpo), p.tx);
      return { headers: r.cabecalhos, viaja: Buffer.from(r.corpo).toString("hex") };
    }
    case "cartao": {
      const c = await abrir(p.frase, "", p);
      return { cartao: await c.cartaoChat(p.epoca) };
    }
    case "cartaoValido":
      return { valido: await K.cartaoValido(p.cartao) };
    case "cifrar": {
      const c = await abrir(p.frase, "", p);
      return await c.cifrarPara(p.cartao, p.texto);
    }
    case "decifrar": {
      const c = await abrir(p.frase, "", p);
      return await c.decifrar(p.msg);
    }
    case "assinarDocumento": {
      const c = await abrir(p.frase, "", p);
      return { assinatura: await c.assinarDocumento(p.doc), chave: c.chavePublica, endereco: c.endereco, fingerprint: c.fingerprint };
    }
    case "confirmarChat": {
      const c = await abrir(p.frase, "", p);
      return { endereco: c.endereco, ...(await c.assinarConfirmacaoChat(p.ids)) };
    }
    case "desafioChat": {
      const c = await abrir(p.frase, "", p);
      return { endereco: c.endereco, resposta: await c.assinarDesafioChat(p.desafio) };
    }
    case "documentoValido":
      return { valida: await K.assinaturaDocumentoValida(p.entrada, p.doc) };
    default:
      throw new Error("op desconhecida: " + p.op);
  }
}
