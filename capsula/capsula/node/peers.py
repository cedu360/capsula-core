"""Lista de peers: como os nós se acham sem depender de um único endereço.

Antes, a rede inteira dependia do `peers.json` com um só endereço
(antes, api.capsuleos.com). Se ele caísse, um nó novo não achava ninguém.

Agora cada nó:
  - começa pelas SEMENTES (sementes.json, que vai junto com o programa) e pelos
    peers que o próprio operador adicionou;
  - pergunta a cada peer quem ELE conhece (GET /node/peers) — troca de endereços;
  - confere cada endereço novo antes de confiar: tem que responder e estar na
    mesma rede (mesmo genesis);
  - esquece quem falha muitas vezes seguidas;
  - se for alcançável pela internet, se anuncia para os peers.

Basta UM endereço vivo, de qualquer origem, para o nó reencontrar a rede.

Dois níveis de confiança, de propósito:
  confiável   sementes + adicionados à mão. Deles o nó BAIXA BLOCOS.
  descoberto  aprendidos com outros nós. Servem para achar mais nós, para o
              chat e para shards — mas não como fonte de blocos.
Motivo: ainda não há consenso. Um bloco que cunha moeda para o atacante é um
bloco perfeitamente válido do ponto de vista de hash. Se qualquer nó descoberto
pudesse alimentar a chain, o primeiro atacante a se anunciar escreveria o
histórico. Isso muda quando existir consenso (CAPSULA_SYNC_FONTES=todos força).
"""

from __future__ import annotations

import ipaddress
import json
import os
import random
import socket
import threading
import time
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit

from capsula.node.config import load_peers, node_dir

ARQUIVO_SEMENTES = Path(__file__).with_name("sementes.json")

MAX_PEERS = 200               # teto total: ninguém enche a lista de lixo
MAX_NOVOS_POR_PEER = 20       # quanto um único peer pode ensinar por rodada
MAX_COMPARTILHADOS = 50
FALHAS_PARA_ESQUECER = 5
ATIVO_SE_OK_HA = 6 * 3600     # só repassa quem respondeu nas últimas 6h
ESQUECE_SE_SUMIDO_HA = 7 * 24 * 3600

CONFIAVEIS = ("semente", "manual")


def permitir_enderecos_locais() -> bool:
    """Só para testes com vários nós na mesma máquina."""
    return os.environ.get("CAPSULA_PEERS_PERMITIR_LOCAL", "") == "1"


def normalizar_url(url: str) -> Optional[str]:
    """http(s)://host[:porta], sem caminho, usuário ou query. None se inválida."""
    try:
        u = urlsplit(str(url or "").strip())
    except Exception:
        return None
    if u.scheme not in ("http", "https") or not u.hostname:
        return None
    if u.username or u.password or u.query or u.fragment or u.path not in ("", "/"):
        return None
    try:
        porta = u.port
    except ValueError:
        return None
    host = u.hostname.lower()
    if ":" in host:                      # IPv6 literal
        host = f"[{host}]"
    return f"{u.scheme}://{host}" + (f":{porta}" if porta else "")


def endereco_publico(url: str, *, permitir_local: Optional[bool] = None) -> bool:
    """O endereço aponta para a internet pública?

    Um nó faz requisições para os endereços que recebe. Sem esta checagem,
    qualquer um mandaria "http://192.168.0.1" ou "http://127.0.0.1:5432" e usaria
    o nó para varrer a rede interna de quem o roda.
    """
    if permitir_local is None:
        permitir_local = permitir_enderecos_locais()
    try:
        host = urlsplit(url).hostname
        if not host:
            return False
        infos = socket.getaddrinfo(host, None)
    except Exception:
        return False
    if permitir_local:
        return True
    ips = {info[4][0] for info in infos}
    try:
        return bool(ips) and all(ipaddress.ip_address(ip.split("%")[0]).is_global for ip in ips)
    except ValueError:
        return False


def carregar_sementes() -> list[str]:
    try:
        dados = json.loads(ARQUIVO_SEMENTES.read_text(encoding="utf-8"))
        return [u for u in (normalizar_url(x) for x in dados) if u]
    except Exception:
        return []


def peers_ativos_salvos(pasta: Optional[Path] = None) -> list[str]:
    """Peers que responderam há pouco, lidos do disco (para chat e shards).

    Não precisa de um GerenciadorPeers vivo: o processo da rede grava o estado,
    e quem só quer a lista lê o arquivo.
    """
    arq = (Path(pasta) if pasta else node_dir()) / "peers_estado.json"
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
    except Exception:
        return []
    agora = time.time()
    return sorted(u for u, e in dados.items()
                  if isinstance(e, dict) and e.get("ok_em")
                  and agora - float(e["ok_em"]) <= ATIVO_SE_OK_HA)


def _head_padrao(url: str) -> Optional[dict]:
    from capsula.node.ledger_sync import ClienteHttp
    return ClienteHttp(url, timeout=6.0).head()


def _peers_de_padrao(url: str) -> Optional[list[str]]:
    import httpx
    try:
        r = httpx.get(url.rstrip("/") + "/node/peers", timeout=6.0)
        if r.status_code != 200 or len(r.content) > 256 * 1024:
            return None
        lista = r.json().get("peers")
        return [str(x) for x in lista] if isinstance(lista, list) else None
    except Exception:
        return None


def _anunciar_padrao(peer: str, minha_url: str) -> bool:
    import httpx
    try:
        r = httpx.post(peer.rstrip("/") + "/node/peers/anunciar",
                       json={"url": minha_url}, timeout=10.0)
        return r.status_code == 200
    except Exception:
        return False


class GerenciadorPeers:
    """Estado dos peers conhecidos, persistido em ~/.capsula/node/."""

    def __init__(
        self,
        genesis_hash: str,
        *,
        pasta: Optional[Path] = None,
        head_de: Callable[[str], Optional[dict]] = _head_padrao,
        peers_de: Callable[[str], Optional[list[str]]] = _peers_de_padrao,
        anunciar: Callable[[str, str], bool] = _anunciar_padrao,
        sementes: Optional[list[str]] = None,
        permitir_local: Optional[bool] = None,
    ):
        self.genesis = genesis_hash
        self.pasta = Path(pasta) if pasta else node_dir()
        self.arquivo = self.pasta / "peers_estado.json"
        self._head_de = head_de
        self._peers_de = peers_de
        self._anunciar = anunciar
        self._permitir_local = permitir_local
        self._lock = threading.RLock()
        self.estado: dict[str, dict] = {}
        self._carregar(carregar_sementes() if sementes is None else sementes)

    # ---- persistência --------------------------------------------------

    def _carregar(self, sementes: list[str]) -> None:
        try:
            if self.arquivo.exists():
                dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
                if isinstance(dados, dict):
                    self.estado = {k: v for k, v in dados.items() if isinstance(v, dict)}
        except Exception:
            self.estado = {}

        eu = os.environ.get("CAPSULA_SELF_URL", "").strip().rstrip("/")
        for s in sementes:
            if eu and str(s).strip().rstrip("/") == eu:
                continue          # o próprio nó semente não é peer de si mesmo
            self._registrar(s, "semente")

        # peers.json é do OPERADOR: este módulo lê, mas nunca reescreve. Se
        # reescrevesse com os peers descobertos, no próximo start eles seriam
        # lidos como adicionados à mão e virariam fonte de blocos.
        if self.pasta == node_dir():
            for p in load_peers():
                self._registrar(p, "manual")
        self._salvar()

    def _salvar(self) -> None:
        with self._lock:
            self.pasta.mkdir(parents=True, exist_ok=True)
            tmp = self.arquivo.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.estado, indent=2), encoding="utf-8")
            tmp.replace(self.arquivo)

    def _registrar(self, url: str, origem: str) -> Optional[str]:
        u = normalizar_url(url)
        if not u:
            return None
        with self._lock:
            atual = self.estado.get(u)
            if atual is None:
                if len(self.estado) >= MAX_PEERS and origem not in CONFIAVEIS:
                    return None
                self.estado[u] = {"origem": origem, "adicionado_em": time.time(),
                                  "ok_em": None, "falhas": 0, "altura": None}
            elif origem in CONFIAVEIS and atual.get("origem") not in CONFIAVEIS:
                atual["origem"] = origem          # promoção, nunca rebaixamento
        return u

    # ---- consultas -----------------------------------------------------

    def conhecidos(self) -> list[str]:
        with self._lock:
            return sorted(self.estado)

    def ativos(self) -> list[str]:
        agora = time.time()
        with self._lock:
            return sorted(u for u, e in self.estado.items()
                          if e.get("ok_em") and agora - e["ok_em"] <= ATIVO_SE_OK_HA)

    def fontes_de_blocos(self) -> list[str]:
        """De quem o nó aceita baixar blocos. Ver docstring do módulo."""
        todos = os.environ.get("CAPSULA_SYNC_FONTES", "") == "todos"
        ativos = set(self.ativos())
        with self._lock:
            return sorted(u for u, e in self.estado.items()
                          if u in ativos and (todos or e.get("origem") in CONFIAVEIS))

    def para_compartilhar(self) -> list[str]:
        """O que este nó conta para os outros: só quem respondeu há pouco e é público."""
        saida = [u for u in self.ativos()
                 if endereco_publico(u, permitir_local=self._permitir_local)]
        random.shuffle(saida)
        return saida[:MAX_COMPARTILHADOS]

    # ---- verificação ---------------------------------------------------

    def verificar(self, url: str) -> Optional[dict]:
        """Confere um peer: responde e está na mesma rede? Atualiza o estado."""
        u = normalizar_url(url)
        if not u or not endereco_publico(u, permitir_local=self._permitir_local):
            return None
        head = self._head_de(u)
        ok = head is not None and str(head.get("genesis") or "") == self.genesis
        with self._lock:
            e = self.estado.get(u)
            if e is not None:
                if ok:
                    e["ok_em"] = time.time()
                    e["falhas"] = 0
                    e["altura"] = head.get("index")
                else:
                    e["falhas"] = int(e.get("falhas") or 0) + 1
        return head if ok else None

    def esquecer_sumidos(self) -> list[str]:
        """Remove quem falhou demais. Sementes nunca saem: podem só estar fora do ar."""
        agora = time.time()
        removidos = []
        with self._lock:
            for u, e in list(self.estado.items()):
                if e.get("origem") in CONFIAVEIS:
                    continue
                ultimo = e.get("ok_em") or e.get("adicionado_em") or 0
                if int(e.get("falhas") or 0) >= FALHAS_PARA_ESQUECER and \
                        (not e.get("ok_em") or agora - ultimo > ESQUECE_SE_SUMIDO_HA):
                    del self.estado[u]
                    removidos.append(u)
        if removidos:
            self._salvar()
        return removidos

    # ---- troca de endereços -------------------------------------------

    def descobrir(self, max_consultados: int = 8) -> dict:
        """Pergunta aos peers quem eles conhecem e confere os novos."""
        consultar = self.ativos() or self.conhecidos()
        random.shuffle(consultar)
        novos: list[str] = []
        for peer in consultar[:max_consultados]:
            lista = self._peers_de(peer)
            if not lista:
                continue
            for candidato in lista[:MAX_NOVOS_POR_PEER]:
                u = normalizar_url(candidato)
                if not u or u in self.estado:
                    continue
                if not endereco_publico(u, permitir_local=self._permitir_local):
                    continue
                if self._registrar(u, "descoberto"):
                    novos.append(u)

        # confere todos (novos e antigos) e limpa quem sumiu
        for u in self.conhecidos():
            self.verificar(u)
        removidos = self.esquecer_sumidos()
        self._salvar()
        return {"novos": novos, "removidos": removidos, "ativos": len(self.ativos()),
                "conhecidos": len(self.estado)}

    def receber_anuncio(self, url: str) -> tuple[bool, str]:
        """Outro nó diz 'estou aqui'. Só entra na lista se for verdade."""
        u = normalizar_url(url)
        if not u:
            return False, "url inválida (use http(s)://host:porta, sem caminho)"
        if not endereco_publico(u, permitir_local=self._permitir_local):
            return False, "endereço não é público"
        if u not in self.estado and len(self.estado) >= MAX_PEERS:
            return False, "lista de peers cheia"
        head = self._head_de(u)
        if head is None:
            return False, "não consegui alcançar esse endereço"
        if str(head.get("genesis") or "") != self.genesis:
            return False, "esse nó está em outra rede (genesis diferente)"
        self._registrar(u, "anunciado")
        self.verificar(u)
        self._salvar()
        return True, "ok"

    def anunciar_para_peers(self, minha_url: str) -> int:
        """Se este nó é alcançável, avisa os peers. Retorna quantos aceitaram."""
        u = normalizar_url(minha_url)
        if not u or not endereco_publico(u, permitir_local=self._permitir_local):
            return 0
        return sum(1 for p in self.ativos() if p != u and self._anunciar(p, u))
