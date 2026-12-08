"""Cliente HTTP para a API ORC."""

from __future__ import annotations

from typing import Any

import requests

from core.api_config import carregar_config, carregar_sessao, limpar_sessao, salvar_sessao
from core.api_exceptions import (
    ApiError,
    ApiIndisponivelError,
    ApiNaoAutenticadoError,
    ConflitoVersaoError,
)

_cliente: "OrcApiClient | None" = None


class OrcApiClient:
    def __init__(self, base_url: str, access_token: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.access_token = access_token
        self.username: str | None = None
        self._me_cache: dict | None = None
        sessao = carregar_sessao()
        if sessao and access_token is None:
            self.access_token = sessao.get("access_token")
            self.username = sessao.get("username")

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        }
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _request(self, method: str, path: str, **kwargs) -> requests.Response:
        try:
            response = requests.request(
                method,
                self._url(path),
                headers=self._headers(),
                timeout=kwargs.pop("timeout", 30),
                **kwargs,
            )
        except requests.RequestException as exc:
            raise ApiIndisponivelError(
                "Não foi possível conectar ao servidor. "
                "Verifique sua internet ou contate o suporte."
            ) from exc
        return response

    def _mensagem_erro(self, response: requests.Response, padrao: str) -> str:
        try:
            corpo = response.json()
            if isinstance(corpo, dict) and corpo.get("detail") is not None:
                detalhe = corpo["detail"]
                if isinstance(detalhe, str):
                    return detalhe
                if isinstance(detalhe, dict) and detalhe.get("mensagem"):
                    return str(detalhe["mensagem"])
        except ValueError:
            pass
        return padrao

    def _tratar_resposta(self, response: requests.Response) -> Any:
        if response.status_code == 401:
            raise ApiNaoAutenticadoError(
                self._mensagem_erro(response, "Sessão expirada. Faça login novamente."),
                401,
            )
        if response.status_code == 403:
            raise ApiError(
                self._mensagem_erro(response, "Acesso negado."),
                403,
            )
        if response.status_code == 409:
            try:
                detalhe = response.json()
            except ValueError:
                detalhe = {"mensagem": response.text}
            if isinstance(detalhe, dict) and detalhe.get("detail") == "conflito_versao":
                payload = detalhe
            elif isinstance(detalhe.get("detail"), dict):
                payload = detalhe["detail"]
            else:
                payload = detalhe
            raise ConflitoVersaoError(
                str(payload.get("mensagem", "Conflito de versão. Recarregue os dados.")),
                versao_atual=payload.get("versao_atual"),
            )
        if response.status_code >= 500:
            mensagem = self._mensagem_erro(
                response,
                "O servidor está temporariamente indisponível.\n"
                "O banco de dados pode estar fora do ar. Tente novamente em instantes.",
            )
            if mensagem.strip().lower() in {"internal server error", "internal server error."}:
                mensagem = (
                    "O servidor está temporariamente indisponível.\n"
                    "O banco de dados pode estar fora do ar. Tente novamente em instantes."
                )
            raise ApiIndisponivelError(mensagem, response.status_code)
        if response.status_code >= 400:
            raise ApiError(
                self._mensagem_erro(response, response.text or "Erro na API."),
                response.status_code,
            )
        if response.status_code == 204:
            return None
        if not response.content:
            return None
        return response.json()

    def health(self) -> bool:
        """True somente se a API e o banco responderem OK."""
        try:
            response = self._request("GET", "/api/health", timeout=5)
            return response.status_code == 200
        except ApiError:
            return False

    def verificar_saude(self) -> None:
        """Levanta ApiIndisponivelError se a API ou o banco estiverem fora."""
        try:
            response = self._request("GET", "/api/health", timeout=5)
        except ApiIndisponivelError:
            raise
        if response.status_code == 200:
            return
        self._tratar_resposta(response)

    def login(self, username: str, password: str, *, timeout: float = 12) -> str:
        response = self._request(
            "POST",
            "/api/auth/login",
            json={"username": username, "password": password},
            timeout=timeout,
        )
        if response.status_code == 401:
            # O servidor diz o motivo ("Usuário inexistente", "Senha incorreta").
            # O texto padrão do 401 ("Sessão expirada") só serve de reserva
            # para outras telas, não para o login.
            raise ApiNaoAutenticadoError(
                self._mensagem_erro(response, "Usuário ou senha incorretos."), 401
            )
        dados = self._tratar_resposta(response)
        token = dados["access_token"]
        self.access_token = token
        self.username = dados.get("username", username)
        self._me_cache = None
        salvar_sessao(token, self.username or username)
        try:
            self.obter_me(usar_cache=False)
        except ApiError:
            pass
        return token

    def logout(self) -> None:
        self.access_token = None
        self.username = None
        self._me_cache = None
        limpar_sessao()

    def trocar_senha(self, senha_atual: str, senha_nova: str) -> dict:
        response = self._request(
            "POST",
            "/api/auth/change-password",
            json={"senha_atual": senha_atual, "senha_nova": senha_nova},
        )
        return self._tratar_resposta(response)

    def obter_me(self, *, usar_cache: bool = True) -> dict:
        if usar_cache and self._me_cache is not None:
            return self._me_cache
        response = self._request("GET", "/api/auth/me", timeout=8)
        dados = self._tratar_resposta(response)
        if isinstance(dados, dict):
            self._me_cache = dados
        return dados

    def definir_meu_nome(self, nome: str) -> dict:
        response = self._request("PATCH", "/api/auth/me/nome", json={"nome": nome})
        dados = self._tratar_resposta(response)
        if isinstance(dados, dict):
            self._me_cache = dados
        return dados

    def definir_nome_usuario(self, user_id: str, nome: str) -> dict:
        response = self._request(
            "PATCH", f"/api/auth/users/{user_id}/nome", json={"nome": nome}
        )
        return self._tratar_resposta(response)

    def listar_usuarios(self) -> list:
        response = self._request("GET", "/api/auth/users")
        return self._tratar_resposta(response)

    def criar_usuario(
        self,
        username: str,
        password: str,
        *,
        admin: bool = False,
        nome: str = "",
    ) -> dict:
        permissions = {"admin": True} if admin else {}
        response = self._request(
            "POST",
            "/api/auth/users",
            json={
                "username": username,
                "password": password,
                "permissions": permissions,
                "nome": nome,
            },
        )
        return self._tratar_resposta(response)

    def redefinir_senha_usuario(self, user_id: str, senha_nova: str) -> dict:
        response = self._request(
            "POST",
            f"/api/auth/users/{user_id}/reset-password",
            json={"senha_nova": senha_nova},
        )
        return self._tratar_resposta(response)

    def definir_usuario_ativo(self, user_id: str, is_active: bool) -> dict:
        response = self._request(
            "PATCH",
            f"/api/auth/users/{user_id}/active",
            json={"is_active": is_active},
        )
        return self._tratar_resposta(response)

    def definir_permissoes_usuario(self, user_id: str, *, admin: bool) -> dict:
        response = self._request(
            "PATCH",
            f"/api/auth/users/{user_id}/permissions",
            json={"admin": admin},
        )
        return self._tratar_resposta(response)

    def excluir_usuario(self, user_id: str) -> None:
        response = self._request("DELETE", f"/api/auth/users/{user_id}")
        self._tratar_resposta(response)

    def get_composicoes_catalogo(self) -> dict:
        response = self._request("GET", "/api/composicoes/catalogo")
        return self._tratar_resposta(response)

    def salvar_estado_previa_custos(self, estado: str) -> dict:
        response = self._request(
            "PATCH",
            "/api/composicoes/catalogo/estado-previa",
            json={"estado": estado},
        )
        return self._tratar_resposta(response)

    def criar_composicao(self, codigo: str, nome: str, unidade: str, componentes=None) -> dict:
        payload = {
            "codigo": codigo,
            "nome": nome,
            "unidade": unidade,
            "componentes": componentes,
        }
        response = self._request("POST", "/api/composicoes", json=payload)
        return self._tratar_resposta(response)

    def atualizar_composicao(self, composicao_id: str, composicao: dict, versao: int) -> dict:
        response = self._request(
            "PUT",
            f"/api/composicoes/{composicao_id}",
            json={"composicao": composicao, "versao": versao},
        )
        return self._tratar_resposta(response)

    def excluir_composicao(self, composicao_id: str) -> None:
        response = self._request("DELETE", f"/api/composicoes/{composicao_id}")
        self._tratar_resposta(response)

    def get_etapas_catalogo(self) -> dict:
        response = self._request("GET", "/api/etapas/catalogo")
        return self._tratar_resposta(response)

    def criar_etapa(self, nome: str) -> dict:
        response = self._request("POST", "/api/etapas", json={"nome": nome})
        return self._tratar_resposta(response)

    def atualizar_etapa(self, etapa_id: str, etapa: dict, versao: int) -> dict:
        response = self._request(
            "PUT",
            f"/api/etapas/{etapa_id}",
            json={"etapa": etapa, "versao": versao},
        )
        return self._tratar_resposta(response)

    def excluir_etapa(self, etapa_id: str) -> None:
        response = self._request("DELETE", f"/api/etapas/{etapa_id}")
        self._tratar_resposta(response)

    def listar_orcamentos(self, q: str | None = None) -> dict:
        params = {"q": q} if q else None
        response = self._request("GET", "/api/orcamentos", params=params)
        return self._tratar_resposta(response)

    def obter_orcamento(self, orcamento_id: str) -> dict:
        response = self._request("GET", f"/api/orcamentos/{orcamento_id}")
        return self._tratar_resposta(response)

    def criar_orcamento(self, nome: str) -> dict:
        response = self._request("POST", "/api/orcamentos", json={"nome": nome})
        return self._tratar_resposta(response)

    def atualizar_orcamento(self, orcamento_id: str, orcamento: dict, versao: int) -> dict:
        response = self._request(
            "PUT",
            f"/api/orcamentos/{orcamento_id}",
            json={"orcamento": orcamento, "versao": versao},
        )
        return self._tratar_resposta(response)

    def renomear_orcamento(self, orcamento_id: str, nome: str, versao: int) -> dict:
        response = self._request(
            "PATCH",
            f"/api/orcamentos/{orcamento_id}/nome",
            json={"nome": nome, "versao": versao},
        )
        return self._tratar_resposta(response)

    def duplicar_orcamento(self, orcamento_id: str, nome: str | None = None) -> dict:
        payload: dict = {}
        if nome is not None:
            payload["nome"] = nome
        response = self._request(
            "POST",
            f"/api/orcamentos/{orcamento_id}/duplicar",
            json=payload,
        )
        return self._tratar_resposta(response)

    def excluir_orcamento(self, orcamento_id: str) -> None:
        response = self._request("DELETE", f"/api/orcamentos/{orcamento_id}")
        self._tratar_resposta(response)

    # Catálogos de anomalias. `area` é "area-privativa" ou "area-comum".
    def obter_catalogo_anomalias(self, area: str) -> dict:
        response = self._request("GET", f"/api/anomalias/{area}")
        return self._tratar_resposta(response)

    def obter_versao_catalogo_anomalias(self, area: str) -> int:
        response = self._request("GET", f"/api/anomalias/{area}/versao", timeout=8)
        return int(self._tratar_resposta(response)["versao"])

    def salvar_catalogo_anomalias(self, area: str, dados: dict, versao: int) -> dict:
        response = self._request(
            "PUT", f"/api/anomalias/{area}", json={"dados": dados, "versao": versao}
        )
        return self._tratar_resposta(response)

    # Rascunhos de Área Comum
    def listar_rascunhos_area_comum(self, q: str | None = None) -> list:
        params = {"q": q} if q else None
        response = self._request("GET", "/api/rascunhos-area-comum", params=params)
        return self._tratar_resposta(response)["rascunhos"]

    def obter_rascunho_area_comum(self, rascunho_id: str) -> dict:
        response = self._request("GET", f"/api/rascunhos-area-comum/{rascunho_id}")
        return self._tratar_resposta(response)

    def criar_rascunho_area_comum(self, nome: str, dados: dict) -> dict:
        response = self._request(
            "POST", "/api/rascunhos-area-comum", json={"nome": nome, "dados": dados}
        )
        return self._tratar_resposta(response)

    def atualizar_rascunho_area_comum(
        self, rascunho_id: str, nome: str, dados: dict, versao: int
    ) -> dict:
        response = self._request(
            "PUT",
            f"/api/rascunhos-area-comum/{rascunho_id}",
            json={"nome": nome, "dados": dados, "versao": versao},
        )
        return self._tratar_resposta(response)

    def excluir_rascunho_area_comum(self, rascunho_id: str) -> None:
        response = self._request("DELETE", f"/api/rascunhos-area-comum/{rascunho_id}")
        self._tratar_resposta(response)


def get_client() -> OrcApiClient:
    global _cliente
    if _cliente is None:
        config = carregar_config()
        _cliente = OrcApiClient(config["base_url"])
    return _cliente


def reiniciar_cliente(base_url: str | None = None, access_token: str | None = None) -> OrcApiClient:
    global _cliente
    config = carregar_config()
    url = (base_url or config["base_url"]).rstrip("/")
    _cliente = OrcApiClient(url, access_token=access_token)
    return _cliente
