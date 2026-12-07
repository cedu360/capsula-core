"""Consenso da rede Capsula.

Três camadas, cada uma num módulo:

  config.py       quem são os validadores e o operador (fixados no bloco genesis)
  autorizacao.py  prova de quem pediu cada evento (assinatura do usuário,
                  transação de dinheiro assinada no navegador, ou do operador)
  regras.py       o que um bloco pode conter — todo nó confere, e um validador
                  só assina bloco que passou
  bft.py          quem propõe cada bloco e quando ele vale: assinatura de mais de
                  2/3 dos validadores (certificado). Bloco certificado é final.

Com a rede configurada sem validadores (padrão até a cerimônia de chaves), o nó
funciona como antes: minera sozinho e sincroniza de peers confiáveis.
"""
