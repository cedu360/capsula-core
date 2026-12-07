#!/usr/bin/env python3
"""Capsula Node Setup — instalador grafico para Windows.

Dois cliques no .exe e a pessoa vira um no da rede:
  1. cria (ou importa) a carteira que recebe os creditos
  2. escolhe a pasta e quantos GB compartilhar
  3. instala e cria o atalho de inicializacao

A seed fica so' na maquina do usuario (~/.capsula/wallet.json).
Nunca e' enviada a servidor nenhum.

Build:  python installer/build_exe.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_NAME = "Capsula Node"
DEFAULT_BOOTSTRAP = "https://no-capsula-production.up.railway.app"
BG = "#0b0f14"
PANEL = "#111823"
FG = "#e2e8f0"
DIM = "#94a3b8"
CYAN = "#22d3ee"
GREEN = "#34d399"
RED = "#f87171"

# Quando empacotado pelo PyInstaller, os arquivos ficam em sys._MEIPASS
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
IS_FROZEN = getattr(sys, "frozen", False)


def rede_do_programa() -> dict:
    """Qual rede este instalador carrega: validadores, quórum e genesis.

    Com validadores na lista, o nó só aceita blocos assinados por eles (consenso).
    Sem validadores, ele fecha os próprios blocos — e a lista faz parte do bloco
    genesis, então mudá-la depois é entrar em OUTRA rede.
    """
    sys.path.insert(0, str(BUNDLE_DIR))
    try:
        from capsula.consenso import config as _cfg
        from capsula.node import genesis as _gen
        c = _cfg.carregar()
        return {"nome": c.nome, "validadores": c.n, "quorum": c.quorum if c.ativo else 0,
                "consenso": c.ativo, "genesis": _gen.hash_esperado(c)}
    except Exception as e:
        return {"nome": "?", "validadores": 0, "quorum": 0, "consenso": False, "erro": str(e)}


def capsula_root() -> Path:
    p = (Path.home() / ".capsula").expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p


def install_dir() -> Path:
    """Onde o programa do no fica instalado."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    p = Path(base) / "CapsulaNode"
    p.mkdir(parents=True, exist_ok=True)
    return p


class Setup(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} — Instalador")
        self.configure(bg=BG)
        self.geometry("620x560")
        self.resizable(False, False)

        self.wallet = None          # objeto Wallet
        self.mnemonic_novo = None   # seed gerada nesta instalacao (pra exibir)
        self.storage_dir = tk.StringVar(value=str(capsula_root() / "node_storage"))
        self.storage_gb = tk.StringVar(value="10")
        self.bootstrap = tk.StringVar(value=DEFAULT_BOOTSTRAP)
        self.port = tk.StringVar(value="8001")
        self.seed_confirmada = tk.BooleanVar(value=False)

        self.frames: dict[str, tk.Frame] = {}
        self._build_header()
        self._build_body()
        self.show("boas_vindas")

    # ---------------- UI base ----------------
    def _build_header(self):
        h = tk.Frame(self, bg=BG)
        h.pack(fill="x", padx=24, pady=(20, 6))
        tk.Label(h, text="⬡  CAPSULA NODE", bg=BG, fg=CYAN,
                 font=("Segoe UI", 18, "bold")).pack(side="left")
        self.step_lbl = tk.Label(h, text="", bg=BG, fg=DIM, font=("Segoe UI", 10))
        self.step_lbl.pack(side="right")
        tk.Label(self, text="Compartilhe espaço em disco e receba créditos por isso.",
                 bg=BG, fg=DIM, font=("Segoe UI", 10)).pack(anchor="w", padx=24)

    def _build_body(self):
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill="both", expand=True, padx=24, pady=14)
        for name, builder in (
            ("boas_vindas", self._page_welcome),
            ("carteira", self._page_wallet),
            ("seed", self._page_seed),
            ("espaco", self._page_storage),
            ("instalando", self._page_install),
            ("pronto", self._page_done),
        ):
            f = tk.Frame(self.body, bg=BG)
            self.frames[name] = f
            builder(f)

    def show(self, name: str):
        for f in self.frames.values():
            f.pack_forget()
        self.frames[name].pack(fill="both", expand=True)
        passos = {"boas_vindas": "1/4", "carteira": "2/4", "seed": "2/4",
                  "espaco": "3/4", "instalando": "4/4", "pronto": "✓"}
        self.step_lbl.config(text=passos.get(name, ""))

    def _btn(self, parent, text, cmd, primary=True):
        return tk.Button(parent, text=text, command=cmd,
                         bg=CYAN if primary else "#1e293b",
                         fg="#06121a" if primary else FG,
                         font=("Segoe UI", 11, "bold"), relief="flat",
                         padx=22, pady=9, cursor="hand2")

    def _card(self, parent):
        c = tk.Frame(parent, bg=PANEL, highlightbackground="#1e293b",
                     highlightthickness=1)
        c.pack(fill="x", pady=8)
        return c

    # ---------------- páginas ----------------
    def _page_welcome(self, f):
        c = self._card(f)
        txt = (
            "Este instalador vai:\n\n"
            "   •  criar (ou importar) a sua carteira\n"
            "   •  reservar um espaço no seu disco para guardar dados da rede\n"
            "   •  deixar o seu computador pronto para receber créditos\n\n"
            "Os dados que você guarda são de terceiros e vêm criptografados:\n"
            "você não consegue ler o conteúdo — só armazena os blocos.\n\n"
            "Sua seed fica somente nesta máquina. Nunca é enviada a servidor."
        )
        tk.Label(c, text=txt, bg=PANEL, fg=FG, justify="left",
                 font=("Segoe UI", 10)).pack(padx=20, pady=18, anchor="w")
        self._btn(f, "Começar  →", lambda: self.show("carteira")).pack(pady=18)

    def _page_wallet(self, f):
        tk.Label(f, text="Sua carteira", bg=BG, fg=FG,
                 font=("Segoe UI", 13, "bold")).pack(anchor="w")
        tk.Label(f, text="É para onde vão os créditos que você receber.",
                 bg=BG, fg=DIM, font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 8))

        c = self._card(f)
        self.wallet_mode = tk.StringVar(value="nova")
        for val, txt in (("nova", "Criar uma carteira nova (recomendado)"),
                         ("import", "Já tenho uma seed (24 ou 12 palavras)")):
            tk.Radiobutton(c, text=txt, variable=self.wallet_mode, value=val,
                           bg=PANEL, fg=FG, selectcolor=PANEL, activebackground=PANEL,
                           activeforeground=CYAN, font=("Segoe UI", 10),
                           command=self._toggle_seed_entry).pack(anchor="w", padx=18, pady=6)

        self.seed_entry = tk.Text(c, height=3, bg="#0d1420", fg=FG, insertbackground=FG,
                                  font=("Consolas", 10), relief="flat", wrap="word")
        self.seed_lbl = tk.Label(c, text="cole suas 24 palavras (ou 12, se a carteira for antiga):", bg=PANEL, fg=DIM,
                                 font=("Segoe UI", 9))

        btns = tk.Frame(f, bg=BG)
        btns.pack(fill="x", pady=16)
        self._btn(btns, "←  Voltar", lambda: self.show("boas_vindas"), False).pack(side="left")
        self._btn(btns, "Continuar  →", self._do_wallet).pack(side="right")

    def _toggle_seed_entry(self):
        if self.wallet_mode.get() == "import":
            self.seed_lbl.pack(anchor="w", padx=18)
            self.seed_entry.pack(fill="x", padx=18, pady=(2, 14))
        else:
            self.seed_lbl.pack_forget()
            self.seed_entry.pack_forget()

    def _page_seed(self, f):
        tk.Label(f, text="⚠  Anote a sua seed AGORA", bg=BG, fg="#fde047",
                 font=("Segoe UI", 13, "bold")).pack(anchor="w")
        tk.Label(f, text="Sem estas 24 palavras não há como recuperar a carteira. "
                         "Ninguém pode recuperá-la por você.",
                 bg=BG, fg=DIM, font=("Segoe UI", 9), wraplength=560,
                 justify="left").pack(anchor="w", pady=(0, 8))

        c = self._card(f)
        self.seed_show = tk.Label(c, text="", bg=PANEL, fg=GREEN, font=("Consolas", 12, "bold"),
                                  wraplength=520, justify="left")
        self.seed_show.pack(padx=20, pady=(20, 8))
        # tranquiliza: mesmo que a janela feche, a seed está gravada
        self.seed_local = tk.Label(c, text="", bg=PANEL, fg=DIM, font=("Segoe UI", 8),
                                   wraplength=520, justify="left")
        self.seed_local.pack(padx=20, pady=(0, 16))

        tk.Checkbutton(f, text="Anotei minha seed em um lugar seguro",
                       variable=self.seed_confirmada, bg=BG, fg=FG, selectcolor=BG,
                       activebackground=BG, activeforeground=CYAN,
                       font=("Segoe UI", 10)).pack(anchor="w", pady=6)

        btns = tk.Frame(f, bg=BG)
        btns.pack(fill="x", pady=10)
        self._btn(btns, "Copiar", self._copy_seed, False).pack(side="left")
        self._btn(btns, "Abrir o arquivo", self._abrir_seed_arquivo, False).pack(side="left", padx=6)
        self._btn(btns, "Continuar  →", self._seed_next).pack(side="right")

    def _abrir_seed_arquivo(self):
        """Abre a cópia em texto — funciona mesmo se a janela fechar depois."""
        caminho = getattr(self, "seed_arquivo", "") or str(capsula_root() / "wallet.json")
        try:
            os.startfile(caminho)  # type: ignore[attr-defined]
        except Exception as e:
            messagebox.showinfo(APP_NAME, f"A seed está salva em:\n\n{caminho}\n\n({e})")

    def _copy_seed(self):
        if self.mnemonic_novo:
            self.clipboard_clear()
            self.clipboard_append(self.mnemonic_novo)
            messagebox.showinfo(APP_NAME, "Seed copiada. Cole em um lugar seguro "
                                          "e prefira anotar em papel.")

    def _seed_next(self):
        if not self.seed_confirmada.get():
            messagebox.showwarning(APP_NAME, "Confirme que anotou a sua seed antes de continuar.")
            return
        self.show("espaco")

    def _page_storage(self, f):
        tk.Label(f, text="Espaço compartilhado", bg=BG, fg=FG,
                 font=("Segoe UI", 13, "bold")).pack(anchor="w")
        tk.Label(f, text="Quanto do seu disco você quer emprestar para a rede.",
                 bg=BG, fg=DIM, font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 8))

        c = self._card(f)
        tk.Label(c, text="Pasta:", bg=PANEL, fg=DIM, font=("Segoe UI", 9)).pack(anchor="w", padx=18, pady=(14, 2))
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x", padx=18)
        tk.Entry(row, textvariable=self.storage_dir, bg="#0d1420", fg=FG,
                 insertbackground=FG, relief="flat", font=("Consolas", 9)).pack(
            side="left", fill="x", expand=True, ipady=5)
        tk.Button(row, text="...", command=self._pick_dir, bg="#1e293b", fg=FG,
                  relief="flat", padx=12, cursor="hand2").pack(side="left", padx=(6, 0))

        tk.Label(c, text="Quantos GB compartilhar:", bg=PANEL, fg=DIM,
                 font=("Segoe UI", 9)).pack(anchor="w", padx=18, pady=(14, 2))
        tk.Entry(c, textvariable=self.storage_gb, bg="#0d1420", fg=FG, width=12,
                 insertbackground=FG, relief="flat", font=("Consolas", 11)).pack(
            anchor="w", padx=18, ipady=5)
        self.disk_lbl = tk.Label(c, text="", bg=PANEL, fg=DIM, font=("Segoe UI", 9))
        self.disk_lbl.pack(anchor="w", padx=18, pady=(4, 16))

        adv = tk.Frame(f, bg=BG)
        adv.pack(fill="x", pady=(4, 0))
        tk.Label(adv, text="Servidor da rede:", bg=BG, fg=DIM, font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(adv, textvariable=self.bootstrap, bg=PANEL, fg=DIM, relief="flat",
                 font=("Consolas", 9), width=32).pack(side="left", padx=6, ipady=3)
        tk.Label(adv, text="porta:", bg=BG, fg=DIM, font=("Segoe UI", 9)).pack(side="left", padx=(8, 0))
        tk.Entry(adv, textvariable=self.port, bg=PANEL, fg=DIM, relief="flat",
                 font=("Consolas", 9), width=7).pack(side="left", padx=6, ipady=3)

        btns = tk.Frame(f, bg=BG)
        btns.pack(fill="x", pady=18)
        self._btn(btns, "←  Voltar", lambda: self.show("carteira"), False).pack(side="left")
        self._btn(btns, "Instalar  →", self._do_install).pack(side="right")

        self._update_disk()

    def _pick_dir(self):
        d = filedialog.askdirectory(initialdir=self.storage_dir.get())
        if d:
            self.storage_dir.set(d)
            self._update_disk()

    def _update_disk(self):
        try:
            p = Path(self.storage_dir.get())
            while not p.exists() and p.parent != p:
                p = p.parent
            free = shutil.disk_usage(str(p)).free / (1024 ** 3)
            self.disk_lbl.config(text=f"livre neste disco: {free:.1f} GB")
        except Exception:
            self.disk_lbl.config(text="")

    def _page_install(self, f):
        tk.Label(f, text="Instalando…", bg=BG, fg=FG,
                 font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(0, 10))
        self.progress = ttk.Progressbar(f, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=6)
        self.log = tk.Text(f, height=14, bg="#06090d", fg="#a7f3d0", relief="flat",
                           font=("Consolas", 9), wrap="word")
        self.log.pack(fill="both", expand=True, pady=10)

    def _log(self, msg: str, pct: int | None = None):
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        if pct is not None:
            self.progress["value"] = pct
        self.update_idletasks()

    def _page_done(self, f):
        tk.Label(f, text="✓  Nó instalado", bg=BG, fg=GREEN,
                 font=("Segoe UI", 15, "bold")).pack(anchor="w", pady=(0, 8))
        c = self._card(f)
        self.done_info = tk.Label(c, text="", bg=PANEL, fg=FG, justify="left",
                                  font=("Consolas", 9), wraplength=520)
        self.done_info.pack(padx=20, pady=18, anchor="w")

        btns = tk.Frame(f, bg=BG)
        btns.pack(fill="x", pady=16)
        self._btn(btns, "Ligar o nó agora", self._start_node).pack(side="left")
        self._btn(btns, "Fechar", self.destroy, False).pack(side="right")

    # ---------------- ações ----------------
    def _do_wallet(self):
        sys.path.insert(0, str(BUNDLE_DIR))
        try:
            from capsula.wallet.capsula_wallet import Wallet
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Falha ao carregar a carteira:\n{e}")
            return

        wpath = capsula_root() / "wallet.json"
        if self.wallet_mode.get() == "import":
            seed = self.seed_entry.get("1.0", "end").strip()
            if not seed:
                messagebox.showwarning(APP_NAME, "Cole as suas 24 palavras (ou 12, se a carteira for antiga).")
                return
            try:
                self.wallet = Wallet(seed)
            except Exception as e:
                messagebox.showerror(APP_NAME, f"Seed inválida:\n{e}")
                return
            self.wallet.save(str(wpath))
            self.show("espaco")
            return

        if wpath.exists():
            if messagebox.askyesno(APP_NAME, "Já existe uma carteira nesta máquina.\n\n"
                                             "Usar a carteira existente?"):
                data = json.loads(wpath.read_text(encoding="utf-8"))
                self.wallet = Wallet(data["mnemonic"])
                self.show("espaco")
                return

        self.wallet = Wallet()
        self.mnemonic_novo = self.wallet.mnemonic
        # grava ANTES de mostrar: se a janela fechar por qualquer motivo, a
        # seed não se perde — é o único dado do sistema que não tem recuperação
        self.wallet.save(str(wpath))
        _registrar(f"carteira criada e salva em {wpath}")

        # cópia extra em texto puro, fácil de achar e abrir no Bloco de Notas
        try:
            backup = capsula_root() / "MINHA_SEED_ANOTE_EM_PAPEL.txt"
            backup.write_text(
                "SUAS 12 PALAVRAS — anote em papel e apague este arquivo\n"
                "=========================================================\n\n"
                f"{self.mnemonic_novo}\n\n"
                f"endereço: {self.wallet.address}\n\n"
                "Sem estas palavras não há como recuperar a conta.\n"
                "Ninguém — nem o projeto — consegue recuperá-la por você.\n",
                encoding="utf-8")
            self.seed_arquivo = str(backup)
        except Exception as e:
            self.seed_arquivo = str(wpath)
            _registrar(f"não consegui gravar o txt da seed: {e!r}")

        self.seed_show.config(text=self.mnemonic_novo)
        self.seed_local.config(text=f"cópia salva em: {self.seed_arquivo}")
        self.show("seed")

    def _do_install(self):
        try:
            gb = float(self.storage_gb.get().replace(",", "."))
            if gb <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning(APP_NAME, "Informe quantos GB compartilhar (número maior que zero).")
            return
        try:
            port = int(self.port.get())
            if not (1 <= port <= 65535):
                raise ValueError
        except ValueError:
            messagebox.showwarning(APP_NAME, "Porta inválida.")
            return

        self.show("instalando")
        threading.Thread(target=self._install_worker, args=(gb, port), daemon=True).start()

    def _install_worker(self, gb: float, port: int):
        try:
            self._log("Preparando pastas…", 10)
            sdir = Path(self.storage_dir.get()).expanduser()
            sdir.mkdir(parents=True, exist_ok=True)
            idir = install_dir()
            self._log(f"  storage: {sdir}")
            self._log(f"  programa: {idir}")

            self._log("Copiando o programa do nó…", 30)
            if IS_FROZEN:
                # o proprio .exe ja' carrega tudo: instala uma copia de si mesmo
                dst = idir / "capsula-node.exe"
                if Path(sys.executable).resolve() != dst.resolve():
                    shutil.copy2(sys.executable, dst)
                runner = f'"{dst}" --run-node'
            else:
                repo = BUNDLE_DIR
                runner = f'"{sys.executable}" "{repo / "capsula-node.py"}" start'
            self._log("  ok")

            rede = rede_do_programa()
            if rede["consenso"]:
                self._log(f"Rede '{rede['nome']}': {rede['validadores']} validadores, "
                          f"quórum {rede['quorum']} — este nó confere e segue os blocos deles")
            else:
                self._log(f"Rede '{rede['nome']}': sem validadores — este nó fecha os "
                          f"próprios blocos e só baixa blocos de peers confiáveis")
            self._log(f"  genesis: {str(rede.get('genesis') or '?')[:16]}…")

            self._log("Criando identidade do nó…", 55)
            sys.path.insert(0, str(BUNDLE_DIR))
            from capsula.node.config import load_or_create_identity, peers_path
            ident = load_or_create_identity()
            self._log(f"  node_id: {ident.node_id}")
            pp = peers_path()
            if not pp.exists():
                pp.write_text(json.dumps([self.bootstrap.get().rstrip("/")], indent=2),
                              encoding="utf-8")

            self._log("Gravando configuração…", 75)
            cfg = {
                "node_id": ident.node_id,
                "address": self.wallet.address,
                "fingerprint": self.wallet.fingerprint,
                "auth_public_key": self.wallet.auth_public_key,
                "storage_dir": str(sdir),
                "storage_gb": gb,
                "bootstrap": self.bootstrap.get().rstrip("/"),
                "port": port,
                "rede": rede["nome"],
                "genesis": rede.get("genesis"),
                "consenso": rede["consenso"],
                "validadores": rede["validadores"],
                "version": 2,
            }
            ndir = capsula_root() / "node"
            ndir.mkdir(parents=True, exist_ok=True)
            (ndir / "node_config.json").write_text(
                json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")

            self._log("Criando atalhos…", 90)
            bat = idir / "Iniciar Capsula Node.bat"
            url = f"http://localhost:{port}"
            # o atalho mostra o endereço em destaque e ABRE o navegador sozinho:
            # sem isso a pessoa liga o nó e não descobre onde usar o sistema
            bat.write_text(
                "@echo off\r\n"
                f"title {APP_NAME}\r\n"
                "echo.\r\n"
                "echo  ============================================================\r\n"
                "echo    CAPSULA OS\r\n"
                "echo  ============================================================\r\n"
                "echo.\r\n"
                f"echo    Use o sistema aqui:  {url}\r\n"
                "echo.\r\n"
                "echo    Esse endereco e' o SEU computador. Enquanto esta janela\r\n"
                "echo    estiver aberta, o Capsula funciona.\r\n"
                "echo.\r\n"
                "echo    Para desligar: feche esta janela.\r\n"
                "echo  ============================================================\r\n"
                "echo.\r\n"
                f'set CAPSULA_NODE_STORAGE_DIR={sdir}\r\n'
                f'start "" /b cmd /c "timeout /t 6 /nobreak >nul & start {url}"\r\n'
                f'{runner} --bootstrap {cfg["bootstrap"]} --port {port} --storage {gb}\r\n'
                "echo.\r\n"
                "echo  O node parou. Veja a mensagem acima.\r\n"
                "pause\r\n", encoding="utf-8")
            self.bat_path = bat
            try:
                desktop = Path.home() / "Desktop"
                if desktop.exists():
                    shutil.copy2(bat, desktop / "Iniciar Capsula Node.bat")
                    self._log(f"  atalho no Desktop")
            except Exception:
                pass

            self._log("Concluído.", 100)
            self.done_info.config(text=(
                f"USE O SISTEMA EM:   http://localhost:{port}\n"
                f"(esse endereço é o seu computador — abre sozinho ao ligar o nó)\n\n"
                f"rede:       {rede['nome']}"
                + (f" — consenso com {rede['validadores']} validadores "
                   f"(quórum {rede['quorum']})\n" if rede["consenso"]
                   else " — sem validadores: este nó fecha os próprios blocos\n")
                + f"recebe em:  {cfg['address']}\n"
                f"node_id:    {cfg['node_id'][:18]}…\n"
                f"storage:    {sdir}  ({gb:g} GB)\n"
                f"carteira:   {capsula_root() / 'wallet.json'}\n\n"
                f"Atalho no Desktop: 'Iniciar Capsula Node'"
            ))
            self.after(400, lambda: self.show("pronto"))
        except Exception as e:
            self._log(f"\nERRO: {e}")
            messagebox.showerror(APP_NAME, f"Falha na instalação:\n{e}")

    def _start_node(self):
        """Liga o nó e abre a interface servida por ELE — não por um site.

        Este é o ponto da arquitetura: o computador do usuário vira o
        servidor. Sem domínio, sem hospedagem, sem ponto único para derrubar.
        """
        try:
            os.startfile(str(self.bat_path))  # type: ignore[attr-defined]
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Não consegui iniciar:\n{e}")
            return

        porta = int(self.port.get() or 8001)
        url = f"http://localhost:{porta}"

        def abrir_quando_subir():
            import urllib.request
            import webbrowser
            # o nó leva alguns segundos para subir; tenta por até ~40s
            for _ in range(40):
                try:
                    with urllib.request.urlopen(url + "/health", timeout=1):
                        webbrowser.open(url)
                        return
                except Exception:
                    time.sleep(1)
            # não subiu a tempo: abre assim mesmo, o usuário recarrega
            webbrowser.open(url)

        threading.Thread(target=abrir_quando_subir, daemon=True).start()
        messagebox.showinfo(
            APP_NAME,
            "O nó está subindo.\n\n"
            f"A interface vai abrir sozinha em {url}\n\n"
            "Esse endereço é o SEU computador: enquanto o nó estiver ligado, "
            "o Capsula funciona aí, sem depender de nenhum site."
        )
        self.destroy()


def _log_path() -> Path:
    return capsula_root() / "instalador.log"


def _registrar(msg: str) -> None:
    """Grava no log do instalador.

    Em modo --windowed o PyInstaller descarta stdout/stderr: sem isto, um erro
    fecha a janela sem deixar rastro nenhum e não há como saber o motivo.
    """
    try:
        import datetime
        with open(_log_path(), "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%d/%m %H:%M:%S}] {msg}\n")
    except Exception:
        pass


def _instalar_captura_de_erros() -> None:
    """Nenhum erro pode fechar a janela em silêncio."""
    import traceback

    def _hook(tipo, valor, tb):
        detalhe = "".join(traceback.format_exception(tipo, valor, tb))
        _registrar("ERRO NÃO TRATADO:\n" + detalhe)
        try:
            messagebox.showerror(
                APP_NAME,
                f"Algo deu errado:\n\n{valor}\n\n"
                f"O detalhe foi salvo em:\n{_log_path()}\n\n"
                f"Se você já criou a carteira, a seed está salva em:\n"
                f"{capsula_root() / 'wallet.json'}"
            )
        except Exception:
            pass

    sys.excepthook = _hook

    # exceções dentro de callbacks do Tk não passam pelo excepthook
    def _tk_hook(self, tipo, valor, tb):  # noqa: ANN001
        _hook(tipo, valor, tb)

    tk.Tk.report_callback_exception = _tk_hook


def main() -> None:
    _instalar_captura_de_erros()
    _registrar(f"iniciando (frozen={IS_FROZEN}) argv={sys.argv[1:]}")

    # modo "rodar o no" (usado pelo atalho, quando empacotado)
    if "--run-node" in sys.argv:
        sys.path.insert(0, str(BUNDLE_DIR))
        sys.argv = [a for a in sys.argv if a != "--run-node"]
        runner = BUNDLE_DIR / "capsula-node.py"
        import runpy
        sys.argv.insert(1, "start")
        try:
            runpy.run_path(str(runner), run_name="__main__")
        except Exception as e:
            _registrar(f"falha ao rodar o nó: {e!r}")
            msg = (f"ERRO ao iniciar o nó: {e}\n"
                   f"Detalhe salvo em: {_log_path()}")
            print("\n" + msg)
            # sem console (modo --windowed) não há stdin: input() levantaria
            # "lost sys.stdin" e esconderia o erro de verdade
            try:
                if sys.stdin and sys.stdin.isatty():
                    input("Pressione ENTER para fechar...")
                else:
                    messagebox.showerror(APP_NAME, msg)
            except Exception:
                pass
        return

    try:
        app = Setup()
        _registrar("janela criada; entrando no loop")
        app.mainloop()
        _registrar("janela encerrada normalmente")
    except Exception as e:
        _registrar(f"falha ao abrir a janela: {e!r}")
        raise


if __name__ == "__main__":
    main()
