"""Gráfico de linha do histórico de preços de um item SINAPI (Tkinter puro)."""

from __future__ import annotations

import tkinter as tk

from ui.temas import cores_tema
from ui.widgets import formatar_moeda_br

MARGEM_ESQ = 78
MARGEM_DIR = 18
MARGEM_TOPO = 14
MARGEM_BAIXO = 26
LINHAS_GRADE = 4
LADO_PONTO = 6
FONTE = ("Arial", 8)
FONTE_DESTAQUE = ("Arial", 8, "bold")


def _valor_curto(valor: float) -> str:
    return formatar_moeda_br(valor)


class GraficoHistorico(tk.Canvas):
    """
    Recebe uma lista de (rótulo do mês, valor ou None) do mais antigo ao mais
    recente. Meses sem preço ficam como falha na linha. Passar o mouse mostra
    o mês e o valor do ponto mais próximo.
    """

    def __init__(self, parent, **kwargs):
        cores = cores_tema(parent)
        self._cores = cores
        super().__init__(
            parent,
            bg=cores.fundo_cartao,
            highlightthickness=1,
            highlightbackground=cores.borda_suave,
            height=200,
            **kwargs,
        )
        self._pontos: list[tuple[str, float | None]] = []
        self._aviso = "Selecione um item para ver o histórico de preços."
        self._coords: list[tuple[float, float, str, float]] = []
        self.bind("<Configure>", lambda _e: self._desenhar())
        self.bind("<Motion>", self._ao_mover)
        self.bind("<Leave>", lambda _e: self.delete("dica"))

    # ----------------------------------------------------------- API

    def mostrar_aviso(self, texto: str) -> None:
        self._pontos = []
        self._aviso = texto
        self._desenhar()

    def mostrar(self, pontos: list[tuple[str, float | None]]) -> None:
        self._pontos = list(pontos)
        self._aviso = "" if any(v is not None for _m, v in pontos) else "Sem preço nos meses disponíveis."
        self._desenhar()

    # --------------------------------------------------------- desenho

    def _desenhar(self) -> None:
        self.delete("all")
        self._coords = []
        largura = self.winfo_width()
        altura = self.winfo_height()
        if largura < 120 or altura < 80:
            return
        cores = self._cores
        if self._aviso:
            self.create_text(
                largura / 2, altura / 2, text=self._aviso, fill=cores.texto_suave,
                font=("Arial", 9), width=largura - 40, justify="center",
            )
            return

        valores = [v for _m, v in self._pontos if v is not None]
        minimo, maximo = min(valores), max(valores)
        if maximo == minimo:
            folga = max(abs(maximo) * 0.05, 1.0)
            minimo, maximo = minimo - folga, maximo + folga
        else:
            folga = (maximo - minimo) * 0.08
            minimo, maximo = minimo - folga, maximo + folga

        x0, x1 = MARGEM_ESQ, largura - MARGEM_DIR
        y0, y1 = MARGEM_TOPO, altura - MARGEM_BAIXO

        def y_de(valor: float) -> float:
            return y1 - (valor - minimo) / (maximo - minimo) * (y1 - y0)

        # Grade horizontal com os valores à esquerda.
        for i in range(LINHAS_GRADE + 1):
            valor = minimo + (maximo - minimo) * i / LINHAS_GRADE
            y = y_de(valor)
            self.create_line(x0, y, x1, y, fill=cores.borda_suave)
            self.create_text(x0 - 6, y, text=_valor_curto(valor), anchor="e",
                             fill=cores.texto_suave, font=FONTE)
        self.create_line(x0, y1, x1, y1, fill=cores.borda)

        n = len(self._pontos)
        passo = (x1 - x0) / (n - 1) if n > 1 else 0

        def x_de(i: int) -> float:
            return (x0 + x1) / 2 if n == 1 else x0 + i * passo

        # Rótulos dos meses: primeiro, último e alguns no meio, sem encavalar.
        max_rotulos = max(2, int((x1 - x0) // 58))
        salto = max(1, -(-n // max_rotulos))
        for i, (mes, _v) in enumerate(self._pontos):
            if i % salto == 0 or i == n - 1:
                if i != n - 1 and n - 1 - i < salto:
                    continue  # não encostar no último
                # Primeiro e último alinhados pela borda, para não serem cortados.
                ancora = "n" if n == 1 else "nw" if i == 0 else "ne" if i == n - 1 else "n"
                self.create_text(x_de(i), y1 + 5, text=mes, anchor=ancora,
                                 fill=cores.texto_suave, font=FONTE)

        # Linha, interrompida onde falta preço.
        trecho: list[float] = []
        for i, (mes, valor) in enumerate(self._pontos):
            if valor is None:
                if len(trecho) >= 4:
                    self.create_line(*trecho, fill=cores.titulo, width=2)
                trecho = []
                continue
            x, y = x_de(i), y_de(valor)
            trecho += [x, y]
            self._coords.append((x, y, mes, valor))
        if len(trecho) >= 4:
            self.create_line(*trecho, fill=cores.titulo, width=2)

        # Pontos quadrados; o último em destaque com o valor ao lado.
        meio = LADO_PONTO / 2
        for x, y, _mes, _valor in self._coords:
            self.create_rectangle(x - meio, y - meio, x + meio, y + meio,
                                  fill=cores.fundo_cartao, outline=cores.titulo, width=2)
        if self._coords:
            x, y, _mes, valor = self._coords[-1]
            self.create_rectangle(x - meio, y - meio, x + meio, y + meio,
                                  fill=cores.titulo, outline=cores.titulo)
            ancora = "e" if x > (x0 + x1) / 2 else "w"
            deslocamento = -8 if ancora == "e" else 8
            self.create_text(x + deslocamento, y - 10, text=formatar_moeda_br(valor),
                             anchor=ancora, fill=cores.texto, font=FONTE_DESTAQUE)

    # ------------------------------------------------------------ dica

    def _ao_mover(self, evento) -> None:
        self.delete("dica")
        if not self._coords:
            return
        x, y, mes, valor = min(self._coords, key=lambda c: abs(c[0] - evento.x))
        if abs(x - evento.x) > 40:
            return
        cores = self._cores
        self.create_line(x, MARGEM_TOPO, x, self.winfo_height() - MARGEM_BAIXO,
                         fill=cores.borda, dash=(2, 2), tags="dica")
        texto = f"{mes}  {formatar_moeda_br(valor)}"
        id_texto = self.create_text(0, 0, text=texto, anchor="nw", font=FONTE_DESTAQUE,
                                    fill=cores.texto, tags="dica")
        esq, topo, dir_, baixo = self.bbox(id_texto)
        larg, alt = dir_ - esq + 12, baixo - topo + 8
        bx = min(max(x + 10, MARGEM_ESQ), self.winfo_width() - MARGEM_DIR - larg)
        by = max(y - alt - 10, 2)
        self.create_rectangle(bx, by, bx + larg, by + alt, fill=cores.fundo_barra,
                              outline=cores.borda, tags="dica")
        self.coords(id_texto, bx + 6, by + 4)
        self.tag_raise(id_texto)
