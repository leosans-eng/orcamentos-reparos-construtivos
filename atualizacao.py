"""Atualização obrigatória do ORC.

Lê version.json no GitHub. Se houver versão nova, baixa o instalador, fecha o
ORC e instala sem perguntas (modo silencioso do Inno Setup).
"""

from __future__ import annotations

import base64
import json
import os
import queue
import subprocess
import ssl
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, cast
from urllib.parse import unquote, urlparse
from tkinter import messagebox, ttk

import certifi
import tkinter as tk

from ui.widgets import aplicar_icone_janela, centralizar_janela, preparar_toplevel

VERSION_JSON_URL = (
    "https://raw.githubusercontent.com/leosans-eng/"
    "orcamentos-reparos-construtivos/main/version.json"
)
INSTALLER_FALLBACK_NAME = "ORC_Instalador.exe"
REQUEST_TIMEOUT_SEC = 60
CHUNK_SIZE = 256 * 1024
# Instalador PyInstaller+Inno costuma ter vários MB; evita reaproveitar .exe parcial.
MIN_INSTALLER_BYTES = 1_000_000
UI_POLL_MS = 100
PROGRESS_UI_INTERVAL_SEC = 0.25


def _ps_single_quote(value: str) -> str:
    """Aspas simples do PowerShell ('' escapa ')."""
    return "'" + value.replace("'", "''") + "'"


def parse_version(value: str) -> tuple[int, ...]:
    text = str(value).strip().lstrip("vV")
    parts: list[int] = []
    for segment in text.split("."):
        segment = segment.split("-")[0].split("+")[0]
        if not segment:
            continue
        if not segment.isdigit():
            break
        parts.append(int(segment))
    return tuple(parts) if parts else (0,)


def is_remote_newer(remote_version: str, local_version: str) -> bool:
    return parse_version(remote_version) > parse_version(local_version)


def _read_version_field(payload: dict) -> str:
    """Aceita 'versao' (legado e padrão do ORC) ou 'version' (compat. com outros projetos)."""
    for key in ("versao", "version"):
        value = str(payload.get(key, "")).strip()
        if value:
            return value
    return ""


def fetch_remote_version_info(
    app_version: str,
    url: str = VERSION_JSON_URL,
    timeout: int = REQUEST_TIMEOUT_SEC,
) -> dict | None:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": f"ORC/{app_version}"},
    )
    with open_url(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        return None
    version = _read_version_field(payload)
    download = str(payload.get("download", "")).strip()
    if not version or not download:
        return None
    return {
        "version": version,
        "download": download,
    }


def format_download_error(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}: {exc.reason or 'erro no servidor'}"
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, ssl.SSLCertVerificationError):
            return (
                "Falha ao verificar certificado SSL do servidor. "
                "Reinstale a versão mais recente do programa ou verifique a conexão com a internet."
            )
        if reason is None:
            return "Falha de conexão com o servidor."
        if isinstance(reason, BaseException):
            text = str(reason).strip()
            return text if text and text.lower() != "none" else repr(reason)
        text = str(reason).strip()
        return text if text and text.lower() != "none" else "Falha de conexão com o servidor."
    if isinstance(exc, ssl.SSLCertVerificationError):
        return (
            "Falha ao verificar certificado SSL do servidor. "
            "Reinstale a versão mais recente do programa ou verifique a conexão com a internet."
        )
    text = str(exc).strip()
    if not text or text.lower() == "none":
        return repr(exc)
    return text


def download_folder() -> Path:
    """Pasta temporária do ORC: o instalador não fica espalhado em Downloads."""
    return Path(tempfile.gettempdir()) / "ORC_atualizacao"


def resolve_download_destination(url: str) -> Path:
    filename = unquote(Path(urlparse(url).path).name)
    if not filename.lower().endswith(".exe"):
        filename = INSTALLER_FALLBACK_NAME
    return download_folder() / filename


def installer_parece_completo(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size >= MIN_INSTALLER_BYTES
    except OSError:
        return False


def create_ssl_context() -> ssl.SSLContext:
    """Usa certificados do certifi (incluso no .exe) para evitar falha de SSL em outros PCs."""
    ca_bundle = certifi.where()
    if Path(ca_bundle).is_file():
        return ssl.create_default_context(cafile=ca_bundle)
    return ssl.create_default_context()


def open_url(request: urllib.request.Request, timeout: int = REQUEST_TIMEOUT_SEC):
    context = create_ssl_context()
    return urllib.request.urlopen(request, timeout=timeout, context=context)


def download_file(
    url: str,
    destination: Path,
    app_version: str,
    *,
    on_progress: Callable[[int, int], None] | None = None,
) -> None:
    """Baixa para ``destination.part`` e renomeia ao concluir (mais seguro com antivírus)."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": f"ORC/{app_version}"},
    )
    partial = destination.with_suffix(destination.suffix + ".part")
    try:
        if partial.exists():
            partial.unlink()
    except OSError:
        pass

    with open_url(request) as response:
        total = int(response.headers.get("Content-Length", 0) or 0)
        content_type = (response.headers.get("Content-Type") or "").lower()
        if "text/html" in content_type:
            raise ValueError(
                "O link de download retornou uma página web em vez do instalador. "
                "Verifique a URL em version.json no GitHub."
            )
        downloaded = 0
        destination.parent.mkdir(parents=True, exist_ok=True)
        with partial.open("wb") as handle:
            while True:
                chunk = response.read(CHUNK_SIZE)
                if not chunk:
                    break
                handle.write(chunk)
                downloaded += len(chunk)
                if on_progress:
                    on_progress(downloaded, total)

        if downloaded <= 0:
            raise OSError("O arquivo baixado está vazio.")
        if total > 0 and downloaded < total:
            raise OSError(
                f"Download incompleto ({downloaded} de {total} bytes). "
                "Tente novamente."
            )
        if downloaded < MIN_INSTALLER_BYTES:
            raise OSError(
                "O arquivo baixado é pequeno demais para ser o instalador. "
                "Verifique a conexão e tente novamente."
            )

    try:
        if destination.exists():
            destination.unlink()
    except OSError:
        pass
    partial.replace(destination)


# Parâmetros do Inno Setup: sem assistente nem perguntas, só a barra de progresso.
# O próprio instalador abre o ORC de novo no fim (ver [Run] em orc_installer.iss).
PARAMETROS_INSTALADOR = "/SILENT /SP- /SUPPRESSMSGBOXES /NORESTART"
LARGURA_TEXTO = 400
SEGUNDOS_ANTES_DE_INSTALAR = 3


class JanelaAtualizacao(tk.Toplevel):
    """Baixa a versão nova, fecha o ORC e instala. Não dá para pular."""

    def __init__(self, root: tk.Misc, info: dict, app_version: str):
        super().__init__(root)
        preparar_toplevel(self)
        self.root = root
        self.info = info
        self.app_version = app_version
        self._encerrada = False
        self._instalando = False
        self._fila_ui: queue.Queue[Callable[[], None]] = queue.Queue()
        self._ultimo_progresso = 0.0
        self._after_fila: str | None = None

        self.title("Atualização do ORC")
        aplicar_icone_janela(self)
        self.resizable(False, False)
        self.transient(cast(tk.Wm, root))
        self.protocol("WM_DELETE_WINDOW", self._pedir_para_fechar)

        quadro = ttk.Frame(self, padding=16)
        quadro.pack(fill="both", expand=True)

        ttk.Label(
            quadro,
            text=f"Nova versão do ORC: {info['version']}",
            font=("", 11, "bold"),
        ).pack(anchor="w")
        ttk.Label(quadro, text=f"Versão instalada: {app_version}").pack(
            anchor="w", pady=(2, 10)
        )
        ttk.Label(
            quadro,
            text=(
                "Para continuar usando o ORC, é preciso atualizar sua versão. "
            ),
            wraplength=LARGURA_TEXTO,
            justify="left",
        ).pack(anchor="w", pady=(0, 12))

        self.status_var = tk.StringVar(value="Preparando o download…")
        ttk.Label(
            quadro, textvariable=self.status_var, wraplength=LARGURA_TEXTO, justify="left"
        ).pack(anchor="w", pady=(0, 6))

        self.progresso = ttk.Progressbar(quadro, mode="indeterminate", length=LARGURA_TEXTO)
        self.progresso.pack(fill="x")
        self.progresso.start(12)

        # Os botões só aparecem se algo der errado.
        self.quadro_botoes = ttk.Frame(quadro)
        ttk.Button(self.quadro_botoes, text="Tentar de novo", command=self._baixar).pack(
            side="left"
        )
        ttk.Button(self.quadro_botoes, text="Fechar o ORC", command=self._fechar_orc).pack(
            side="right"
        )

        self.update_idletasks()
        centralizar_janela(self, root)
        # O texto do status muda de tamanho; a janela acompanha para nada ser cortado.
        self.status_var.trace_add("write", lambda *_: self.after_idle(self._ajustar_altura))
        try:
            self.grab_set()
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass

        self.bind("<Destroy>", self._ao_destruir, add="+")
        # Poll na thread da UI — nunca chamar after() a partir da thread de rede.
        self._after_fila = self.after(UI_POLL_MS, self._processar_fila_ui)
        self._after_inicio: str | None = self.after(200, self._baixar)

    def _ao_destruir(self, evento) -> None:
        if evento.widget is self:
            self._parar_agendamentos()

    def _parar_agendamentos(self) -> None:
        """Para a animação e os polls (senão o Tk tenta rodá-los depois de fechar)."""
        self._encerrada = True
        try:
            self.progresso.stop()
        except tk.TclError:
            pass
        for nome in ("_after_fila", "_after_inicio"):
            after_id = getattr(self, nome, None)
            setattr(self, nome, None)
            if after_id is None:
                continue
            try:
                self.after_cancel(after_id)
            except (tk.TclError, ValueError):
                pass

    def fechar_sem_sair(self) -> None:
        """Fecha só esta janela (a de baixo vai ser destruída, ex.: login → Hub)."""
        self._parar_agendamentos()
        try:
            self.grab_release()
            self.destroy()
        except tk.TclError:
            pass

    def _ajustar_altura(self) -> None:
        """Cresce (ou encolhe) a janela até caber todo o conteúdo, sem sair do lugar."""
        try:
            self.update_idletasks()
            largura = max(self.winfo_width(), self.winfo_reqwidth())
            self.geometry(
                f"{largura}x{self.winfo_reqheight()}+{self.winfo_x()}+{self.winfo_y()}"
            )
        except tk.TclError:
            pass

    # ------------------------------------------------------------ fila da UI

    def _processar_fila_ui(self) -> None:
        self._after_fila = None
        if self._encerrada:
            return
        try:
            while True:
                callback = self._fila_ui.get_nowait()
                try:
                    callback()
                except tk.TclError:
                    pass
        except queue.Empty:
            pass
        try:
            if self.winfo_exists():
                self._after_fila = self.after(UI_POLL_MS, self._processar_fila_ui)
        except tk.TclError:
            pass

    def _agendar_ui(self, callback: Callable[[], None]) -> None:
        if not self._encerrada:
            self._fila_ui.put(callback)

    # ------------------------------------------------------------ download

    def _baixar(self) -> None:
        self._after_inicio = None
        self.quadro_botoes.pack_forget()
        destino = resolve_download_destination(self.info["download"])
        if installer_parece_completo(destino):
            self._ao_baixar(destino)
            return
        self.status_var.set("Baixando a atualização…")
        self.progresso.stop()
        self.progresso.configure(mode="indeterminate")
        self.progresso.start(12)
        threading.Thread(target=self._baixar_em_segundo_plano, args=(destino,), daemon=True).start()

    def _baixar_em_segundo_plano(self, destino: Path) -> None:
        def ao_progredir(feito: int, total: int) -> None:
            agora = time.monotonic()
            # Evita enfileirar milhares de atualizações da barra.
            if agora - self._ultimo_progresso < PROGRESS_UI_INTERVAL_SEC and feito < total:
                return
            self._ultimo_progresso = agora
            if total > 0:
                self._agendar_ui(lambda p=min(100, feito * 100 // total): self._mostrar_progresso(p))

        try:
            download_file(self.info["download"], destino, self.app_version, on_progress=ao_progredir)
            if not installer_parece_completo(destino):
                raise OSError("O arquivo baixado está incompleto.")
        except Exception as exc:
            detalhe = format_download_error(exc)
            self._agendar_ui(lambda d=detalhe: self._ao_falhar(
                "Não foi possível baixar a atualização. Confira a internet e tente de novo.", d
            ))
            return
        self._agendar_ui(lambda: self._ao_baixar(destino))

    def _mostrar_progresso(self, percentual: int) -> None:
        self.status_var.set(f"Baixando a atualização… {percentual}%")
        if str(self.progresso.cget("mode")) != "determinate":
            self.progresso.stop()
            self.progresso.configure(mode="determinate", maximum=100)
        self.progresso["value"] = percentual

    def _ao_baixar(self, caminho: Path) -> None:
        self._instalando = True
        self.progresso.stop()
        self.progresso.configure(mode="determinate", maximum=100, value=100)
        self.status_var.set(
            "Pronto. O ORC vai fechar e a atualização começa em seguida. \n\n"
            "Se o Windows pedir permissão, clique em Sim."
        )
        self.after(SEGUNDOS_ANTES_DE_INSTALAR * 1000, lambda: self._instalar(caminho))

    def _ao_falhar(self, mensagem: str, detalhe: str = "") -> None:
        self._instalando = False
        self.progresso.stop()
        self.progresso.configure(mode="determinate", value=0)
        self.status_var.set(f"{mensagem}\n\nDetalhe: {detalhe}" if detalhe else mensagem)
        self.quadro_botoes.pack(fill="x", pady=(12, 0))

    # ------------------------------------------------------------ instalação

    def _instalar(self, caminho: Path) -> None:
        if not _agendar_instalador_apos_saida(caminho):
            self._ao_falhar(
                "Não foi possível abrir o instalador. Feche o ORC e abra este arquivo:",
                str(caminho),
            )
            return
        self._sair()

    def _pedir_para_fechar(self) -> None:
        if self._instalando:
            return
        if messagebox.askyesno(
            "Atualização do ORC",
            "Sem esta atualização não dá para usar o ORC.\n\nFechar o ORC agora?",
            parent=self,
        ):
            self._fechar_orc()

    def _fechar_orc(self) -> None:
        self._sair()

    def _sair(self) -> None:
        """Encerra o processo na hora (libera os arquivos para o instalador)."""
        self._encerrada = True
        reiniciar_coordenador_atualizacao()
        try:
            self.root.winfo_toplevel().destroy()
        except tk.TclError:
            pass
        os._exit(0)


def _agendar_instalador_apos_saida(caminho: Path) -> bool:
    """
    Abre o instalador ~2 s depois, por um processo à parte, quando o ORC já fechou.

    Usa PowerShell com -EncodedCommand (UTF-16): um .bat corromperia acentos no
    caminho (ex.: Usuário).
    """
    pasta = _ps_single_quote(str(caminho.parent.resolve()))
    arquivo = _ps_single_quote(str(caminho.resolve()))
    parametros = _ps_single_quote(PARAMETROS_INSTALADOR)
    ps = (
        "Start-Sleep -Seconds 2; "
        f"Start-Process -FilePath {arquivo} -ArgumentList {parametros} "
        f"-WorkingDirectory {pasta}"
    )
    codificado = base64.b64encode(ps.encode("utf-16-le")).decode("ascii")
    try:
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-WindowStyle",
                "Hidden",
                "-EncodedCommand",
                codificado,
            ],
            close_fds=True,
            # DETACHED_PROCESS quebra -EncodedCommand (o instalador nunca abre).
            # CREATE_NO_WINDOW evita console; o processo sobrevive ao os._exit.
            creationflags=(
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            ),
        )
    except OSError:
        return False
    return True


def reiniciar_coordenador_atualizacao() -> None:
    """Para de vigiar a janela atual (logout ou troca login → Hub)."""
    with _coordenador_lock:
        if _coordenador is not None:
            _coordenador.desligar_ui()


def iniciar_verificacao_atualizacao(
    root: tk.Misc,
    app_version: str,
    *,
    url: str = VERSION_JSON_URL,
) -> None:
    """
    Procura versão nova (uma vez por execução) e mostra a atualização em ``root``.

    É chamado no login e de novo no Hub: se a busca terminar depois que a pessoa
    entrou, a atualização aparece no Hub do mesmo jeito.
    """
    if os.environ.get("SKIP_UPDATE_CHECK", "").strip() in ("1", "true", "yes"):
        return

    global _coordenador
    with _coordenador_lock:
        if _coordenador is None or _coordenador.app_version != app_version:
            _coordenador = _CoordenadorAtualizacao(app_version, url=url)
        coordenador = _coordenador

    coordenador.registrar_janela(root)


class _CoordenadorAtualizacao:
    """
    Uma única busca em thread de rede; a janela é aberta por poll na thread da UI,
    porque o Tk não aceita chamadas vindas de outra thread.
    """

    _POLL_MS = 200

    def __init__(self, app_version: str, *, url: str = VERSION_JSON_URL):
        self.app_version = app_version
        self.url = url
        self._lock = threading.Lock()
        self._info: dict | None = None
        self._busca_iniciada = False
        self._busca_concluida = False
        self._janela: JanelaAtualizacao | None = None
        self._poll_id: str | None = None
        self._poll_parent: tk.Misc | None = None

    def registrar_janela(self, parent: tk.Misc) -> None:
        self._iniciar_busca_se_preciso()
        self._iniciar_poll(parent)

    def desligar_ui(self) -> None:
        """Solta a janela atual sem descartar o resultado da busca."""
        self._cancelar_poll()
        janela, self._janela = self._janela, None
        if self._viva(janela):
            janela.fechar_sem_sair()

    def _iniciar_busca_se_preciso(self) -> None:
        with self._lock:
            if self._busca_iniciada:
                return
            self._busca_iniciada = True
        threading.Thread(target=self._buscar, daemon=True).start()

    def _buscar(self) -> None:
        info = None
        try:
            remoto = fetch_remote_version_info(self.app_version, self.url)
            if remoto and is_remote_newer(remoto["version"], self.app_version):
                info = remoto
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError):
            # Sem internet não há como atualizar: o ORC segue normalmente.
            info = None
        with self._lock:
            self._info = info
            self._busca_concluida = True

    def _cancelar_poll(self) -> None:
        poll_id, poll_parent = self._poll_id, self._poll_parent
        self._poll_id = None
        self._poll_parent = None
        if poll_id is None or poll_parent is None:
            return
        try:
            poll_parent.after_cancel(poll_id)
        except (tk.TclError, ValueError):
            pass

    @staticmethod
    def _viva(widget: tk.Misc | None) -> bool:
        if widget is None:
            return False
        try:
            return bool(widget.winfo_exists())
        except tk.TclError:
            return False

    def _iniciar_poll(self, parent: tk.Misc) -> None:
        self._cancelar_poll()
        if not self._viva(parent):
            return
        self._poll_parent = parent

        def tick() -> None:
            self._poll_id = None
            try:
                if not self._viva(parent) or self._viva(self._janela):
                    return
                with self._lock:
                    info = self._info
                    concluida = self._busca_concluida
                if info is not None and parent.winfo_viewable():
                    self._janela = JanelaAtualizacao(parent, info, self.app_version)
                    return
                # Continua esperando a busca terminar ou a janela de baixo aparecer
                # (uma janela filha de uma janela escondida ficaria invisível).
                if not concluida or info is not None:
                    self._poll_id = parent.after(self._POLL_MS, tick)
            except (tk.TclError, RuntimeError):
                return

        try:
            self._poll_id = parent.after(self._POLL_MS, tick)
        except (tk.TclError, RuntimeError):
            self._poll_id = None
            self._poll_parent = None


_coordenador: _CoordenadorAtualizacao | None = None
_coordenador_lock = threading.Lock()
