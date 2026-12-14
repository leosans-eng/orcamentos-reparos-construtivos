# ORC — Orçamentos de Reparos Construtivos

Aplicativo desktop para elaboração de orçamentos de reparos de vícios construtivos, com base nos preços do **SINAPI** (Sistema Nacional de Preços e Índices da Construção Civil).

Desenvolvido em **Python** com interface **Tkinter**, voltado ao uso em perícias e laudos de vícios construtivos.

**Versão atual: 1.6.7**

## Destaques da 1.6.0

- **Módulo de Área Comum**: orçamento de reparos em áreas comuns de condomínios, com várias estruturas (blocos, salão de festas etc.), desenho da planta, visão isométrica do prédio e cálculo dos quantitativos pelas anomalias
- **ORCCAD**: desenho de plantas com ferramentas no estilo CAD, que calcula área e perímetro na hora; funciona dentro da Área Comum ou sozinho, pelo Hub
- **SINAPI pelo servidor**: preços, pesquisas e histórico vêm do servidor da equipe; a SINAPI deste computador fica como reserva caso o servidor ou a internet caiam
- **Consulta SINAPI renovada**: busca com palavras em qualquer ordem, escolha de regime (desonerado ou não), histórico de preços em gráfico e tabela e os insumos de cada composição

## Funcionalidades

### Hub principal

Tela inicial com acesso aos módulos:

| Módulo | Status | Descrição |
|--------|--------|-----------|
| **Área Privativa** | Disponível | Orçamento de reparos em unidades autônomas, com planta e autor do Idebras |
| **Área Comum** | Disponível | Orçamento de reparos em áreas comuns de condomínios |
| **Consulta SINAPI** | Disponível | Pesquisa de composições e insumos, com histórico de preços |
| **ORCCAD** | Disponível | Desenho de plantas com cálculo de área e perímetro |
| **Orçamento Customizado** | Disponível | Montagem livre do orçamento com etapas e itens |
| **Composições Próprias** | Disponível | Cadastro de composições com insumos SINAPI ou de mercado |
| **Etapas pré-definidas** | Disponível | Modelos de etapas com itens SINAPI e composições próprias |

### Área Privativa

- Cadastro de metragens por cômodo (piso, revestimento argamassado e cerâmico)
- Integração com o **Idebras**: seleção pesquisável de conjunto e planta, visualização dos ambientes e preenchimento das metragens
- Importação do **autor** a partir de pareceres finalizados (nome do cliente e/ou conjunto); o conjunto, a planta e o estado são carregados em seguida
- **Estado** preenchido pela cidade do conjunto, com aviso se o município for ambíguo ou não reconhecido
- Seleção de anomalias mapeadas em `anomalias_area_privativa.json`, com cômodos permitidos por anomalia
- Prévia das composições SINAPI de cada anomalia adicionada
- Cálculo automático de quantidades e valores com base nas composições SINAPI
- Agrupamento por tipo de reparo (pisos cerâmicos, azulejos, trincas, esquadrias, umidade, DR etc.)
- Aplicação de **BDI**, **aluguel** e opção de **eventuais** (10%)
- Desfazer e refazer alterações no orçamento
- Exportação do orçamento para **Excel** (.xlsx)

A conexão com o Idebras usa `user_idebras` e `password_idebras` no arquivo `.env` **somente na máquina de desenvolvimento**. Esse arquivo não vai para o git. Ao gerar o instalador, as credenciais são **criptografadas** e embutidas no pacote (`dados/idebras.dat`): o programa descriptografa em memória, e quem abrir a pasta do ORC não encontra usuário e senha em texto.

### Área Comum

O orçamento é montado em três abas:

1. **Dados iniciais**: o condomínio é dividido em **estruturas** (blocos padrão, blocos especiais e outras edificações, como salão de festas), cada uma com as próprias medidas, percentuais, esquadrias e planta, organizadas em partes recolhíveis (Prédio, Cobertura, Fachada, Hall). Caixas, calçadas e observações valem para o condomínio inteiro. Ao lado ficam o **ORCCAD**, a planta e a **visão isométrica** da estrutura em edição.
2. **Anomalias**: cada anomalia escolhida traz o reparo, o local e o percentual do quantitativo; o valor é calculado a partir das medidas da aba 1. Também há as **etapas padrão** do orçamento (serviços preliminares etc.).
3. **Orçamento**: grade de etapas e itens SINAPI ou composições próprias, com inserção por busca ou código, **UF por item**, BDI e dicas ao parar o mouse sobre as colunas editáveis.

Outros recursos:

- **Rascunhos** em arquivo JSON (novo, abrir, salvar e salvar como) e **salvamento automático**, oferecido de volta ao reabrir o módulo
- Aviso ao abrir um rascunho se algum item mudou ou deixou de existir na SINAPI
- O rodapé mostra quanto o total mudou após cada edição (ex.: `+ R$ 12.340,00`)
- Ao salvar, o orçamento vai para o módulo **Orçamento Customizado** (banco compartilhado)
- Cadastro das anomalias de área comum (administradores), com fatores de cálculo, em `anomalias_area_comum.json`

### ORCCAD

- Desenho de plantas em metros, com polilinha (tecla **L**), retângulo, **Orto**, **Polar**, snap nos pontos, guias, deslocamento (offset), mover e cotas
- Os **cômodos** fechados são encontrados sozinhos, com área e perímetro de cada um e o total; um clique copia a medida
- Nomes dos cômodos com lista dos nomes padrão (Sala, Circulação, Dormitórios…), e a tabela sempre na mesma ordem
- **Espessura** das paredes externas e internas (e, com o botão direito, de uma parede só): a área e o perímetro passam a ser os úteis
- **Portas** (tecla **P**): já abrem para dentro do cômodo, encostando na parede mais próxima (0,80 m; 0,70 m no banheiro); só completam o desenho, sem mudar medidas
- Dentro da Área Comum, uma planta por estrutura, salva no rascunho
- Pelo Hub (**Ferramentas → ORCCAD**), funciona sozinho e salva desenhos em arquivos `.orccad`

### Orçamento Customizado

- Múltiplos orçamentos salvos no **banco compartilhado** (criar, renomear, excluir e alternar entre eles)
- Estrutura em **etapas** (grupos) com itens **SINAPI** ou **composições próprias**
- Inserção por busca, por código rápido, a partir do catálogo de composições ou de **etapas pré-definidas** (com filtro por digitação)
- Busca SINAPI por código com ordenação por relevância (exato, prefixo, substring)
- Reordenação de etapas e itens; edição de quantidades (com **expressões**) e custos
- Edição do nome da etapa **no local** (sem pop-up)
- **UF por item** e **substituição automática** ao trocar o estado de referência
- **Calculadora** integrada ao módulo
- **BDI** configurável e seleção de **estado** de referência para preços
- **Importação** de planilhas sintéticas exportadas pelo sistema **i9**
- Menu do botão direito na lista de orçamentos (abrir, copiar, editar nome, excluir), com **F2** para renomear e **Delete** para excluir
- Filtros que ignoram acentos (`AGUA` encontra `ÁGUA`)
- **Exportação** para Excel em quatro modelos:
  - **Atualização** (+ documento Word)
  - **Enviar ao Perito** (planilha com fórmulas)
  - **Parecer Inicial** (+ documento Word)
  - **Orçamentos Customizados** (layout dedicado)

### Composições Próprias

- Catálogo compartilhado de composições com código, nome, unidade e custo estimado
- Componentes vindos da base **SINAPI** ou cadastrados como **mercado** (preço manual)
- Prévia de custo por estado (UF) selecionado
- Composições cadastradas ficam disponíveis no módulo **Orçamento Customizado** em qualquer máquina conectada à mesma API

### Etapas pré-definidas

- Cadastro de modelos de etapa com itens **SINAPI** e **composições próprias** já incluídos
- Modelos reutilizáveis no **Orçamento Customizado** (inserção rápida de etapas completas)
- Persistência no **banco compartilhado**, visível para todos os usuários do servidor

### Consulta SINAPI

- Busca por palavras em **qualquer ordem** (com sinônimos) ou pelo código, filtrando por **estado** (UF), **unidade** e tipo
- Escolha do **regime**: não desonerado (padrão) ou desonerado
- Painel do item selecionado com:
  - **Histórico de preços** em gráfico e tabela, a partir do primeiro mês com preço do item no estado
  - **Insumos da composição**, com as composições auxiliares abertas sob demanda e a divisão do custo (material, mão de obra, equipamento etc.)

### SINAPI pelo servidor (com reserva local)

Os preços, as pesquisas e o histórico da SINAPI vêm do **servidor da equipe** (API AV SI). Ao abrir o ORC, os códigos usados nos orçamentos, composições próprias, etapas e anomalias são buscados num pedido só; o que já veio fica guardado enquanto o programa estiver aberto.

A **SINAPI mais recente também fica salva neste computador**, como reserva. Na inicialização, o app verifica no site da Caixa se há uma referência mais nova; os arquivos são baixados, processados e guardados em `sinapi/sinapi_processado/`. Se o servidor ou a internet caírem, o ORC passa a usar essa reserva sem interromper o trabalho, avisa no rodapé e tenta reconectar a cada minuto.

O rodapé mostra a referência em uso e de onde ela vem, por exemplo `10/2026 (servidor)` ou `10/2026 (deste computador)`.

### Atualização do aplicativo

Ao abrir, o app consulta o arquivo [`version.json`](version.json) no repositório GitHub. Se houver versão mais nova, a atualização é **obrigatória e automática**: o ORC baixa o instalador, fecha, instala sem perguntas (só o Windows pede permissão) e abre de novo já atualizado. Isso vale na tela de login e também no Hub, se a pessoa entrar antes de a verificação terminar. Sem internet, o ORC segue normalmente.

### Configurações

No hub, o botão **Configurações** abre um diálogo para **reverificar a base SINAPI** manualmente, acompanhar o status do servidor, gerenciar a conta e **escolher o tema visual** (Padrão ORC, Sun Valley, Azure ou Forest). Trocar o tema não perde o trabalho aberto.

A seção **Servidor da SINAPI** mostra se o servidor está respondendo, permite testar a conexão e traz os números da sessão (tempo da carga inicial, pedidos, pesquisas e quedas).

### API e banco compartilhados

A partir da **1.3.0**, composições próprias, etapas pré-definidas e orçamentos customizados não ficam mais apenas em arquivos JSON locais: são lidos e gravados por meio de uma **API FastAPI** com **PostgreSQL** (ou banco configurado no servidor).

Assim, qualquer computador com o ORC instalado e autenticado na mesma URL de API enxerga e atualiza o **mesmo conjunto de dados**.

## Requisitos

- **Windows** 10 ou superior
- **Python** 3.10+ (para desenvolvimento)
- Conexão com a internet (preços SINAPI pelo servidor, conexão com a API, atualização da reserva SINAPI e verificação de versão do app)

## Instalação (usuário final)

1. Baixe o instalador mais recente na [página de releases](https://github.com/leosans-eng/orcamentos-reparos-construtivos/releases) ou pelo link em `version.json`.
2. Execute `ORC_Instalador_1.6.7.exe` (ou o instalador indicado em `version.json`) e siga o assistente. O app será instalado em `C:\ORC` por padrão.
3. Abra o ORC e faça **login** com seu usuário.

## Desenvolvimento

### 1. Clonar o repositório

```bash
git clone https://github.com/leosans-eng/orcamentos-reparos-construtivos.git
cd orcamentos-reparos-construtivos
```

### 2. Criar ambiente virtual e instalar dependências

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Executar em modo desenvolvimento

```bash
python app.py
```

> **Nota:** na primeira execução, o app tentará baixar a base SINAPI. Se não houver conexão, coloque manualmente um CSV processado em `sinapi/sinapi_processado/` ou um arquivo `sinapi_precos.csv` na raiz do projeto como fallback. Para pular a verificação de atualização do app durante o desenvolvimento: `$env:SKIP_UPDATE_CHECK = "1"`. Para usar a Área Privativa com o Idebras em desenvolvimento, crie um `.env` na raiz com `user_idebras` e `password_idebras`.

### 4. Chave do servidor da SINAPI

Em desenvolvimento, a chave fica no `.env` da raiz, na linha `api_key_sinapi=...`. Sem ela, o ORC usa a SINAPI deste computador. **Nunca** colocar a chave em código, no README ou em qualquer arquivo versionado: o `.env` e o `dados/sinapi_api.dat` estão no `.gitignore`.

Ao gerar o instalador, `setup/empacotar_chave_sinapi_api.py` criptografa a chave em `dados/sinapi_api.dat`, que vai dentro do pacote (o mesmo processo das credenciais do Idebras). O executável instalado só lê essa versão criptografada.

Variáveis de ambiente úteis em desenvolvimento:

| Variável | Efeito |
|----------|--------|
| `ORC_SINAPI_LOCAL=1` | Usa só a SINAPI deste computador, sem o servidor (ex.: medir desempenho) |
| `ORC_SINAPI_API_URL` | Troca o endereço do servidor da SINAPI |
| `SKIP_UPDATE_CHECK=1` | Pula a verificação de nova versão do app |

### 5. Pacote `orc_motor` (contas sem tela)

As contas que não dependem da tela ficam em `orc_motor/`, usado pelo ORC e pelo AV SI. Dentro dele: nada de `tkinter`, disco ou rede; só a biblioteca padrão do Python 3.11; dinheiro em `Decimal`.

```powershell
uv pip install pytest            # uma vez
.venv\Scripts\python.exe -m pytest   # roda os testes de orc_motor/tests
```

Os desenhos de referência ficam em `orc_motor/tests/desenhos/`, com o resultado esperado em `esperados.json`. Se um resultado mudar de propósito, regrave com `python -m orc_motor.tests.gerar_esperados` e revise a diferença.

Outro projeto instala o pacote pelo git, numa versão marcada:

```
pip install "orc-motor @ git+https://github.com/leosans-eng/orcamentos-reparos-construtivos@<tag>"
```

## Dados: o que é compartilhado e o que fica no PC

| Tipo de dado | Onde fica | Compartilhado? |
|--------------|-----------|----------------|
| Orçamentos customizados | Banco via API | Sim |
| Composições próprias | Banco via API | Sim |
| Etapas pré-definidas | Banco via API | Sim |
| Preços, pesquisas e histórico SINAPI | Servidor da SINAPI (API AV SI) | Sim |
| SINAPI de reserva (mais recente) | `sinapi/` na pasta do programa | Não (por máquina) |
| Mapeamento de anomalias (`anomalias_area_privativa.json` e `anomalias_area_comum.json`) | Pasta do programa (substituído na atualização) | Não (por máquina) |
| Rascunhos da Área Comum e salvamento automático | `area_comum_rascunhos/` em `%LOCALAPPDATA%\ORC\` (no desenvolvimento, em `dados_usuario/`) | Não (por máquina) |
| Desenhos do ORCCAD avulso (`.orccad`) | `orccad_desenhos/` na mesma pasta | Não (por máquina) |
| Credenciais do Idebras e chave do servidor da SINAPI | Criptografadas no pacote (não há `.env` na pasta instalada) | — |
| Preferências de login (URL / usuário / senha salvos) | Configuração local do desktop | Não (por máquina) |

Arquivos JSON de orçamentos, composições e etapas em `%LOCALAPPDATA%\ORC\` ou `dados_usuario/` só existem no **modo offline** / legado de testes; no fluxo normal com login, a fonte da verdade desses dados é o **banco no servidor**.

## Estrutura do projeto

```
orcamentos-reparos-construtivos/
├── app.py                          # Ponto de entrada, login e navegação
├── app_offline.py                  # Modo offline (testes, sem API)
├── ORCCAD.py                       # Abre o ORCCAD sozinho (desenvolvimento)
├── app_paths.py                    # Caminhos (dev, executável e dados locais)
├── atualizacao.py                  # Verificação de atualização do app via GitHub
├── anomalias_area_privativa.json   # Mapeamento anomalia → composições SINAPI (área privativa)
├── anomalias_area_comum.json       # Catálogo de anomalias da área comum
├── version.json                    # Versão e link do instalador (publicado no GitHub)
├── dados/
│   └── municipios_uf.json          # Município → UF (IBGE), para o estado do conjunto
├── assets/                         # Ícones e modelos de planilha/Word para exportação
├── core/
│   ├── app_state.py                # Estado global, APP_VERSION, callbacks SINAPI
│   ├── api_client.py               # Cliente HTTP da API / autenticação
│   ├── idebras_client.py           # Login e consulta ao Idebras (conjuntos, plantas, autores)
│   ├── idebras_secrets.py          # Criptografia das credenciais (Idebras e SINAPI) no .exe
│   ├── municipios_br.py            # Resolução de UF pela cidade do conjunto
│   ├── vicios_storage.py           # Leitura/gravação de anomalias e cômodos permitidos
│   ├── sinapi_loader.py            # Carregamento e recarga da SINAPI deste computador
│   ├── sinapi_busca.py             # Pesquisa na SINAPI (regras comuns ao servidor e à base local)
│   ├── sinapi_api.py               # Cliente do servidor da SINAPI (preços, lote, histórico, insumos)
│   ├── sinapi_remota.py            # SINAPI pelo servidor, com a base local como reserva
│   ├── texto_busca.py              # Comparação de textos sem acentos para filtros
│   ├── area_comum_anomalias.py     # Leitura e gravação do catálogo da Área Comum
│   ├── area_comum_orcamento.py     # Orçamento da Área Comum (anomalias e etapas padrão)
│   ├── area_comum_storage.py       # Rascunhos e salvamento automático
│   ├── orccad_storage.py           # Abre e grava arquivos .orccad no disco
│   ├── orcamento_customizado.py    # Modelo de dados do orçamento customizado
│   ├── orcamento_storage.py        # Persistência dos orçamentos (API)
│   ├── composicoes_proprias.py     # Modelo de composições e componentes
│   ├── composicoes_proprias_storage.py
│   ├── etapas_predefinidas.py      # Modelo de etapas pré-definidas
│   ├── etapas_predefinidas_storage.py
│   ├── exportacao_planilha_orcamento.py
│   ├── importacao_i9.py            # Importação de planilhas do sistema i9
│   ├── planilha_sintetica.py
│   └── formatador_sinapi/          # Formatação dos modelos de exportação (1–4)
├── orc_motor/                      # As contas do ORC sem tela (também usadas pelo AV SI)
│   ├── numeros.py                  # Decimal e o único arredondamento (2 casas, metade para cima)
│   ├── orcamento.py                # Preços, parâmetros, linhas, seções e totais
│   ├── privativa.py                # Orçamento da Área Privativa e títulos da planilha
│   ├── comum/                      # Área Comum
│   │   ├── calculos.py             # Dos números digitados aos quantitativos
│   │   ├── condominio.py           # Estruturas, locais e formato do rascunho
│   │   ├── anomalias.py            # Catálogo, fórmulas e quantidades
│   │   ├── percentuais.py          # Percentuais da aba 1 que saem das anomalias
│   │   ├── montagem.py             # Seções e serviços do orçamento, ainda sem preço
│   │   └── orcamento.py            # orcar_condominio e leitura do rascunho
│   ├── catalogo.py                 # Lê os catálogos de anomalias entregues pela API
│   ├── identificadores.py          # Ids fixos das anomalias e dos itens
│   ├── comodos.py                  # Lista fixa de cômodos e nomes do Idebras
│   ├── desenho/
│   │   ├── geometria.py            # Geometria e snap do ORCCAD
│   │   ├── edicao.py               # Seleção, mover, apagar e cotas do ORCCAD
│   │   ├── comodos.py              # Encontra os cômodos fechados de uma planta
│   │   ├── modelo.py               # Desenho, Camada, portas e nomes dos cômodos
│   │   ├── portas.py               # Para que lado a porta abre e a largura padrão
│   │   ├── medidas.py              # Cômodos, as 8 medidas da estrutura e o volume (3D)
│   │   └── arquivo.py              # Formato .orccad, com checagem da versão
│   └── tests/                      # Testes do pacote (pytest) e desenhos de referência
├── pyproject.toml                  # Torna o orc_motor instalável (o app usa requirements.txt)
├── docs/
│   └── SISTEMA-ATUALIZACAO.md      # Documentação técnica do atualizador
├── ui/
│   ├── dialogo_login.py            # Tela de login (URL, usuário, senha)
│   ├── hub.py                      # Tela inicial com cartões dos módulos
│   ├── area_privativa.py           # Módulo de orçamento (área privativa)
│   ├── area_comum.py               # Módulo de orçamento (área comum), abas 2 e 3
│   ├── area_comum_dados.py         # Aba 1 da Área Comum (estruturas do condomínio)
│   ├── dialogo_config_anomalias_area_comum.py  # Cadastro de anomalias da área comum (admin)
│   ├── orccad.py                   # Janela do ORCCAD
│   ├── desenho_2d.py               # Área de desenho do ORCCAD
│   ├── orcamento_customizado.py    # Módulo de orçamento livre
│   ├── composicoes_proprias.py     # Cadastro de composições próprias
│   ├── etapas_predefinidas.py      # Cadastro de etapas pré-definidas
│   ├── consulta_sinapi.py          # Módulo de consulta SINAPI
│   ├── grafico_historico.py        # Gráfico do histórico de preços
│   ├── dialogo_configuracoes.py    # SINAPI, conta, tema e usuários
│   ├── temas.py                    # Temas visuais (ORC, Sun Valley, Azure, Forest)
│   ├── dialogo_config_anomalias.py # Cadastro de anomalias (admin)
│   ├── dialogo_importar_autor_idebras.py
│   ├── dialogo_ambientes_planta.py # Ambientes da planta Idebras
│   ├── dialogo_previa_anomalia.py  # Prévia SINAPI da anomalia
│   ├── grade_orcamento.py          # Grade hierárquica etapas/itens
│   ├── icones.py                   # Ícones SVG (tksvg) para botões e cartões
│   ├── dialogo_importar_i9.py
│   ├── dialogo_selecionar_modelo_planilha.py
│   └── widgets.py                  # Componentes visuais reutilizáveis
├── sinapi/
│   ├── atualizador_sinapi.py       # Download e gestão de versões SINAPI
│   └── extrair_sinapi.py           # Processamento do arquivo de referência
└── setup/
    ├── create_exe.bat              # Gera dist\ORC\ORC.exe (PyInstaller)
    ├── orc_installer.bat           # create_exe.bat + Inno Setup
    ├── orc_installer.iss           # Definição do instalador Windows
    ├── empacotar_credenciais_idebras.py
    ├── empacotar_chave_sinapi_api.py  # Criptografa a chave do servidor da SINAPI
    └── read_app_version.py         # Lê a versão de core/app_state.py
```

## Gerar executável e instalador

Pré-requisitos adicionais:

- [Inno Setup 6](https://jrsoftware.org/isinfo.php)

Com o ambiente virtual ativo:

```bash
setup\orc_installer.bat
```

Saídas:

- `dist\ORC\ORC.exe` — executável portátil
- `setup\output\ORC_Instalador_1.6.7.exe` — instalador Windows

Após publicar uma nova versão, atualize `version.json` no GitHub com a versão e o link do instalador correspondente.

## SINAPI de reserva (neste computador)

| Pasta / arquivo | Descrição |
|-----------------|-----------|
| `sinapi/sinapi_referencia/` | Arquivos ZIP/CSV baixados da Caixa |
| `sinapi/sinapi_processado/` | CSVs processados prontos para uso |
| `sinapi/status.json` | Status da última verificação (gerado em runtime) |
| `sinapi_precos.csv` | Fallback local na raiz (opcional, ignorado pelo git) |

Essas pastas guardam a SINAPI de reserva. A referência em uso aparece no rodapé, com a origem: `10/2026 (servidor)` ou `10/2026 (deste computador)`.

## Histórico de versões

### 1.6.7

- Anomalias novas do servidor aparecem sem reabrir o ORC, na Área Privativa e na Área Comum
- Área Privativa: o aluguel pode ficar em branco. Com aluguel zerado, a linha não aparece na planilha
- Área Privativa: a conexão com o Idebras começa logo após o login

### 1.6.6

- **ORCCAD, portas**: tecla P; botão direito na porta para trocar a dobradiça, o sentido ou a largura, ou apagar
- **ORCCAD, paredes**: espessura para as externas e para as internas, e cada parede interna pode ter a sua; as paredes aparecem com a espessura real
- **ORCCAD, cômodos**: lista sempre na mesma ordem, com sugestão de nomes; ao abrir um desenho, não aparecem mais os cômodos do anterior
- Área Privativa: nas anomalias, o grupo de reparo virou "Título no orçamento", com os títulos padrão ou um novo
- Área Privativa: a planilha não repete mais o título de uma seção
- Corrigido 1 centavo a menos em algumas linhas de valor alto
- As anomalias ganham um código fixo, que não muda quando o nome muda
- Os cálculos passaram para o pacote `orc_motor`, usado também pelo AV SI

### 1.6.5

- Janela de atualização mais enxuta: só a versão nova, a barra de progresso e um aviso curto na hora de instalar

### 1.6.4

- **Rascunhos de Área Comum no servidor**: ficam disponíveis para toda a equipe, com busca, exclusão e importação dos arquivos antigos deste computador
- **Anomalias pelo servidor**: as listas de Área Privativa e Área Comum são as mesmas em todos os computadores, e quem altera salva para todos; sem rede, o ORC usa a última cópia baixada
- **Nome da conta**: cada usuário pode colocar o próprio nome em Configurações
- Administração de usuários: colunas **Nome** e **Último acesso**, e botão para editar o nome
- Área Comum: os percentuais da aba 1 seguem as anomalias (o maior % entre elas), com marca de "automático" ou "manual"; o entulho passa a contar as tampas
- Área Privativa: aviso quando a planta do Idebras tem ambientes que não batem com os cômodos
- Mesma regra de arredondamento na tela, no Excel e no Word: os totais agora fecham entre eles
- Saíram o % de tabeira da aba 1 e o campo de troca de calçadas, que não eram mais usados

### 1.6.3

- **Atualização automática e obrigatória**: o ORC baixa a versão nova, fecha, instala sozinho e abre de novo; não há mais botões para escolher
- A atualização aparece também depois do login (antes, entrar rápido fazia o aviso ser pulado)

### 1.6.2

- Área Comum: a lista de anomalias voltou a aparecer no programa instalado
- Consulta SINAPI: saiu a frase de variação do custo em relação ao mês anterior, em Ver insumos

### 1.6.1

- Janela de atualização se ajusta ao texto: os botões não ficam mais cortados nos temas Sun Valley, Azure e Forest
- Botões desativados legíveis nos temas escuros (Forest e Azure)
- Endereços do GitHub trocados para o nome novo do repositório (`orcamentos-reparos-construtivos`)

### 1.6.0

- Lançamento do módulo de **Área Comum**: condomínio com várias estruturas (blocos padrão, blocos especiais e outras edificações), três abas (Dados iniciais, Anomalias e Orçamento), rascunhos com salvamento automático e orçamento salvo no Orçamento Customizado
- **Visão isométrica** do prédio, com platibanda, sombra e quantidade de blocos
- **ORCCAD**: desenho de plantas no estilo CAD com área e perímetro dos cômodos; também abre sozinho pelo Hub e salva arquivos `.orccad`
- Novas anomalias de área comum (acessibilidade, iluminação, elétrica e outras) e cadastro com fatores de cálculo
- **SINAPI pelo servidor**: preços, pesquisas e histórico vêm do servidor da equipe, com a SINAPI deste computador como reserva e reconexão automática
- **Consulta SINAPI**: busca com palavras em qualquer ordem, regime desonerado ou não, histórico de preços (gráfico e tabela) e insumos de cada composição
- Configurações: seção **Servidor da SINAPI** com teste de conexão e números da sessão
- Hub: indicador da situação da SINAPI, ícones por tipo de orçamento e navegação pelo teclado
- Login: senha salva protegida pelo Windows e mensagens de erro mais claras
- Trocar o tema não perde mais o trabalho aberto
- Orçamento Customizado: menu do botão direito na lista de orçamentos, dicas nas colunas editáveis e filtros que ignoram acentos

### 1.5.2

- **Temas visuais** em Configurações: Padrão ORC, Sun Valley, Azure e Forest (claro e escuro), aplicados em todo o aplicativo
- Melhorias na configuração da interface da **Área Privativa**

### 1.5.0

- Integração da **Área Privativa** com o **Idebras**: conjuntos, plantas e ambientes
- Importação do **autor** pelos pareceres finalizados (nome e/ou conjunto), carregando conjunto, planta e estado
- A pesquisa de autores passa a pedir **Todos** no paginador do Idebras, para listar o conjunto inteiro de uma vez
- Preenchimento das **metragens** a partir da planta (com visualização opcional dos ambientes)
- **UF** definida pela cidade do conjunto, com base nos municípios do IBGE
- **Prévia** das etapas SINAPI de cada anomalia (ícone de lupa)
- Desfazer e refazer (Ctrl+Z / Ctrl+Y) na Área Privativa
- Ampulheta de carregamento nas consultas ao Idebras

### 1.4.0

- É possível alterar a **UF de um único item**, para permitir que um item da SINAPI seja utilizado em qualquer estado
- **Substituição automática** de itens que existem em um estado, mas não em outro
- Melhorias na barra de seleção de **Etapa Modelo**, permitindo digitar para filtrar
- Melhoria na busca de item SINAPI por código: ordenação por relevância (código exato → prefixo → substring). Exemplo: ao buscar `142`, o item `142` aparece no topo
- Função de **expressões nos quantitativos**, para contas rápidas no campo de quantidade
- **Calculadora** no Orçamento Customizado
- Removida a janela pop-up para troca de nome de etapas; a edição passa a ser feita **no local**

### 1.3.0

- **Tela de login** com URL da API, usuário e senha (opção de salvar credenciais neste computador)
- **Armazenamento compartilhado** em banco de dados via API: orçamentos customizados, composições próprias e etapas pré-definidas passam a ser comuns a todos os PCs que acessam o mesmo servidor
- **Logout** no hub para encerrar a sessão e autenticar outro usuário

### 1.2.0

- Corrigido bug onde os valores de uma planilha importada do i9 não eram atualizados automaticamente até que o Estado fosse trocado. Agora, assim que a planilha é importada, a atualização já é feita automaticamente.
- Composições próprias deprecadas agora são mantidas ao importar do i9, para facilitar a edição do item e manter seu quantitativo. O aviso pop-up ainda aparece.
- Correção de vírgulas em separadores de milhares para números com casas decimais (diversos ajustes para evitar possíveis erros futuros).
- Botões 'Editar item' e 'Editar nome da etapa' foram removidos, pois agora é possível dar dois cliques em um item ou etapa para abrir a caixa de edição.
- Cores na tabela de Orçamento Customizado ajustadas para maiores contrastes.
- Correção de orçamentos gerados pularem as linhas vazias (etapas sem itens). São etapas que devem aparecer normalmente na tabela gerada com "A ORÇAR" escrito no lugar do valor. 
- Correção de Modelos 1 e 3 não seguirem o número da estrutura do orçamento (sempre começava com 0).
- Novo botão 'Trocar ordem da etapa'.
- Ajustes na interface de 'Nova composição' para facilitar a inserção de dados.
- A prévia de custos na configuração de composições próprias agora é, por padrão, SP. Mantém o estado usado por último pelo usuário.
- Ao editar um item para sua substituição em 'Orçamento Customizado', aparecerá um rodapé de comparação entre o antigo e o novo, para facilitar a diferenciação.
- Corrigido bug visual de 'flash' na tela antes de abrir alguma caixa de preenchimento ou janela de busca da SINAPI.
- Nova função de configurar etapas pré-definidas que já vem com itens da SINAPI. Pode ser acessada pelo Hub.
- 3 botões de reordenar etapas removidos. Agora essa ação pode ser feita ao dar um duplo clique no número do item.
- Acrescenta diversos ícones para facilitar a identificação das opções e criar memória muscular.
- "Inserir itens" agora fica no centro da tela.
- Criado menu de Configurações. Atualmente, a única opção é a de verificar novamente alguma atualização da SINAPI, essencial para momentos de instabilidade do servidor da Caixa.

## Autor

Léo Santos — [leosans-eng/orcamentos-reparos-construtivos](https://github.com/leosans-eng/orcamentos-reparos-construtivos)
