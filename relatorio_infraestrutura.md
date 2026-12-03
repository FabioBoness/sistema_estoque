# Relatório Técnico — Infraestrutura em Nuvem, Arquitetura e Soluções do Sistema Super Estoque

## 1. Visão Geral do Projeto

O **Super Estoque** é uma aplicação web e mobile (PWA) voltada ao controle de almoxarifado e gestão de inventário multiusuário. Cada usuário autenticado gerencia seu próprio catálogo de itens com acompanhamento de quantidades, cálculo automático de valores estocados, relatórios consolidados, geração de etiquetas físicas com QR Code e sincronização em massa via API REST.

### Atendimento aos Requisitos Avaliativos

| Requisito | Solução Implementada |
| :--- | :--- |
| **Responsividade hospedada na infra** | Interface moderna e sóbria (temas claro e escuro, zero emojis, ícones vetoriais SVG), CSS Grid/Flexbox, tabelas com rolagem responsiva, breakpoints móveis (`<= 820px` e `<= 600px`) e folha de impressão dedicada (`@media print`). |
| **Versão mobile (PWA) hospedada na infra** | Aplicação instalável em Android, iOS e Desktop via Web App Manifest (`/manifest.json`), ícones PNG (`192x192`, `512x512`, `maskable` e `apple-touch-icon`), Service Worker (`/sw.js`), tela offline (`/offline/`) e suporte a instalação (`beforeinstallprompt`) sobre HTTPS. |
| **Desenvolvimento de API na infra** | API REST JSON própria de **Importação e Sincronização em Lote (*Bulk Upsert*)** (`/api/itens/lote/`, `/api/itens/`, `/api/itens/<codigo>/`, `/api/health/`) com autenticação híbrida (HTTP Basic Auth + Sessão/CSRF), console interativo em `/api/docs/` e integração externa com a **GoQR API** para etiquetas. |
| **Infraestrutura Cloud / DevOps** | Implantação em nuvem no modelo **PaaS (Render)** com **Infraestrutura como Código (IaC)** via `render.yaml`, banco **PostgreSQL gerenciado**, servidor WSGI **Gunicorn**, arquivos estáticos com **WhiteNoise** e entrega contínua (CI/CD) integrada ao GitHub. |

---

## 2. Arquitetura e Configuração da Infraestrutura em Nuvem

A aplicação foi implantada na plataforma cloud **Render** (modelo **Platform as a Service — PaaS**), separando a camada de aplicação da camada de persistência em serviços gerenciados independentes dentro da mesma rede privada.

### 2.1 Diagrama de Arquitetura

```mermaid
flowchart LR
    subgraph Cliente["Camada do Cliente"]
        WEB["Navegador Desktop / Mobile"]
        PWA["App Instalado (PWA + Service Worker)"]
        EXT["Cliente Externo (Postman / cURL / ERP)"]
    end

    subgraph Cloud["Infraestrutura Cloud - Render PaaS"]
        PROXY["Proxy Reverso + HTTPS / TLS"]
        WSGI["Web Service Python 3.12.7\nGunicorn (WEB_CONCURRENCY=2)"]
        DJANGO["Aplicação Django 6.0.4\nMVT + API REST + WhiteNoise"]
        DB[("PostgreSQL Gerenciado\nsuper-estoque-db (SSL)")]
    end

    subgraph Externo["Serviços Externos"]
        GH["GitHub (CI/CD Auto-Deploy)"]
        GOQR["GoQR API\napi.qrserver.com"]
    end

    WEB -->|HTTPS| PROXY
    PWA -->|HTTPS| PROXY
    EXT -->|HTTPS + Basic Auth| PROXY
    PROXY --> WSGI
    WSGI --> DJANGO
    DJANGO -->|psycopg2 + SSL| DB
    DJANGO -->|HTTP GET PNG| GOQR
    GH -.->|Webhook Push main| WSGI
```

### 2.2 Infraestrutura como Código (IaC) — `render.yaml`

Todo o provisionamento em nuvem está declarado de forma reproduzível no arquivo [render.yaml](render.yaml) (Render Blueprint), eliminando configurações manuais repetitivas:

- **Banco de Dados Gerenciado (`super-estoque-db`):**
  - **SGBD:** PostgreSQL gerenciado no plano `free` (database `almoxarifado`, usuário `almoxarifado_user`).
  - **Conexão:** credenciais e *connection string* (`DATABASE_URL`) geradas automaticamente pelo Render e injetadas de forma segura no Web Service via rede interna, com SSL obrigatório em produção (`ssl_require=True`).
- **Serviço Web (`super-estoque`):**
  - **Runtime:** Python `3.12.7` (fixado via variável `PYTHON_VERSION` e arquivo [.python-version](.python-version), garantindo compatibilidade com Django 6.0.4).
  - **Servidor de Aplicação WSGI:** `gunicorn almoxarifado.wsgi:application` com `WEB_CONCURRENCY=2` (2 processos workers concorrentes).
  - **HTTPS / TLS:** certificado gerenciado automaticamente pelo Render na camada de proxy reverso, com cabeçalho `X-Forwarded-Proto` reconhecido pelo Django (`SECURE_PROXY_SSL_HEADER`).

### 2.3 Pipeline de Build e Entrega Contínua (CI/CD)

O repositório no **GitHub** está conectado ao Render com **deploy automático** na branch `main`. A cada `git push`, o Render executa o script [build.sh](build.sh) com `set -o errexit` (interrompendo o deploy caso qualquer etapa falhe):

1. `pip install -r requirements.txt` — instala as dependências de produção (Django, Gunicorn, psycopg2-binary, Pillow, dj-database-url e WhiteNoise).
2. `python manage.py collectstatic --no-input` — coleta e prepara todos os arquivos estáticos (incluindo os ícones do PWA em `static/icons/` e assets do Django) para `staticfiles/`.
3. `python manage.py migrate` — aplica automaticamente eventuais migrations pendentes no PostgreSQL gerenciado.
4. Inicialização do servidor **Gunicorn** expondo a aplicação via WSGI (`almoxarifado.wsgi:application`).

### 2.4 Variáveis de Ambiente e Gestão de Segredos

Em [almoxarifado/settings.py](almoxarifado/settings.py), a aplicação adota o princípio de configuração por ambiente (*Twelve-Factor App*): nenhuma credencial real é armazenada no código-fonte ou no histórico do Git.

| Variável | Origem em Produção (Render) | Finalidade |
| :--- | :--- | :--- |
| `DATABASE_URL` | Injetada do banco `super-estoque-db` | String de conexão completa do PostgreSQL gerenciado (parseada via `dj-database-url` com `conn_max_age=600` e SSL). |
| `SECRET_KEY` | Gerada automaticamente (`generateValue: true`) | Chave criptográfica do Django para sessões, tokens CSRF e assinaturas. |
| `DEBUG` | `"False"` (definida em `render.yaml`) | Desativa páginas de depuração e ativa proteções de produção (cookies seguros, SSL no banco, WhiteNoise comprimido). |
| `RENDER_EXTERNAL_HOSTNAME` | Injetada automaticamente pelo Render | Adicionada dinamicamente a `ALLOWED_HOSTS` e `CSRF_TRUSTED_ORIGINS` (`https://<host>`). |
| `PYTHON_VERSION` | `"3.12.7"` | Fixa a versão do interpretador Python no container de build/execução. |
| `WEB_CONCURRENCY` | `"2"` | Define a quantidade de workers do Gunicorn. |
| `DB_*` (`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`) | Arquivo `.env` local (ignorado no `.gitignore`) | Usadas apenas em desenvolvimento local quando `DATABASE_URL` não está definida; documentadas em [.env.example](.env.example). |

### 2.5 Entrega de Arquivos Estáticos

Como o Django não serve arquivos estáticos diretamente com `DEBUG=False`, a infraestrutura utiliza o middleware **WhiteNoise** (`whitenoise.middleware.WhiteNoiseMiddleware`) com `CompressedStaticFilesStorage`, servindo diretamente os assets de `STATIC_ROOT` (`staticfiles/`) com compressão e cabeçalhos de cache eficientes, sem necessidade de um servidor Nginx ou bucket S3 separado.

> [!NOTE]
> **Particularidades do plano gratuito (Free Tier) do Render:** o Web Service entra em modo de hibernação (*standby*) após cerca de 15 minutos sem requisições, levando de 30 a 50 segundos para inicializar no primeiro acesso (*cold start*). O banco PostgreSQL gratuito permanece ativo por 30 dias após a criação, suficiente para o ciclo acadêmico e a apresentação.

---

## 3. Tecnologias, Linguagens e Bibliotecas

| Camada | Tecnologia / Versão | Papel no Sistema |
| :--- | :--- | :--- |
| **Linguagem Backend** | Python `3.12.x` | Lógica de negócio, views, API REST, integração HTTP e composição de imagens. |
| **Framework Web** | Django `6.0.4` | Arquitetura MVT, ORM, migrations, autenticação, sessões, formulários e proteção CSRF. |
| **Servidor WSGI** | Gunicorn `>= 23.0.0` | Servidor HTTP WSGI de produção multi-worker no Linux/Render. |
| **Banco de Dados** | PostgreSQL + `psycopg2-binary` | Persistência relacional de usuários, sessões, categorias e itens de estoque. |
| **Configuração DB Cloud** | `dj-database-url` `>= 2.2.0` | Leitura e configuração automática do `DATABASE_URL` com SSL e pooling. |
| **Arquivos Estáticos** | WhiteNoise `>= 6.8.0` | Entrega comprimida de arquivos estáticos (ícones PWA e assets) em produção. |
| **Processamento de Imagem** | Pillow (`PIL`) `>= 11.0.0` | Composição da etiqueta PNG para download (nome, código e QR Code) e geração dos ícones do PWA. |
| **Frontend** | HTML5, CSS3, JavaScript (ES6+), SVG | Interface responsiva com variáveis CSS (tema claro/escuro), máscara monetária, filtro instantâneo e impressão (`@media print`). |
| **Tipografia** | Google Fonts (`Inter`) | Família tipográfica moderna e legível com suporte a numerais tabulares (`tabular-nums`). |

---

## 4. Soluções Desenvolvidas

### 4.1 Arquitetura de Software e Isolamento Multiusuário
- O projeto segue o padrão **MVT (Model–View–Template)** do Django, estendido por duas camadas dedicadas:
  - [estoque/services.py](estoque/services.py): isola a comunicação com a API externa de QR Code e a renderização de etiquetas PNG via Pillow.
  - [estoque/api.py](estoque/api.py): isola os endpoints REST JSON, autenticação híbrida, validação e lógica de *Bulk Upsert*.
- **Isolamento por usuário:** todos os registros de `Item` são vinculados ao modelo `User` (`usuario = ForeignKey(User)`). Todas as views web e endpoints da API filtram explicitamente por `usuario=request.user`, impedindo acesso ou manipulação de itens pertencentes a outras contas (mitigação de **IDOR**).

### 4.2 Interface Responsiva e Acessibilidade Visual
- Sistema de **Tema Claro e Escuro** baseado em CSS Custom Properties (`:root` e `[data-theme="dark"]`), com detecção automática da preferência do sistema operacional (`prefers-color-scheme`) e persistência em `localStorage`, sincronizando também a cor da barra de status mobile (`<meta name="theme-color">`).
- Substituição completa de emojis por **ícones vetoriais SVG** inline uniformes.
- Layout adaptável para desktop, tablets e smartphones (`viewport-fit=cover`, barra de navegação rolável em telas menores, cards em grade fluida e `.table-responsive`).

### 4.3 Versão Mobile — Progressive Web App (PWA)
- **Web App Manifest (`/manifest.json`):** configura nome, `start_url: "/"`, `scope: "/"`, modo `display: "standalone"` (experiência de aplicativo em tela cheia) e ícones (`192x192`, `512x512` e `maskable`).
- **Service Worker ([templates/sw.js](templates/sw.js)):** servido na raiz (`/sw.js`) com cabeçalhos `Cache-Control: no-cache` e `Service-Worker-Allowed: /`:
  - **Pré-cache:** manifest, ícones do app e tela offline (`/offline/`).
  - **Navegação (*Network-First*):** sempre busca páginas autenticadas na rede para manter saldos atualizados e evitar vazamento de cache entre sessões, exibindo [templates/offline.html](templates/offline.html) quando o dispositivo perde conexão.
  - **Estáticos (*Cache-First*):** entrega rápida dos ícones e do manifest.
- **Instalação assistida:** interceptação de `beforeinstallprompt` exibindo o botão **Instalar App** no cabeçalho em navegadores compatíveis, além de suporte a iOS via `apple-mobile-web-app-capable` e `apple-touch-icon`.

---

## 5. APIs Desenvolvidas e Integradas

### 5.1 API REST Própria — Importação e Sincronização em Lote (*Bulk Upsert*)

Desenvolvida em [estoque/api.py](estoque/api.py) para permitir integração com ERPs, planilhas automatizadas ou clientes externos, além de oferecer um console interativo em [templates/api_docs.html](templates/api_docs.html) (`/api/docs/`).

| Método | Endpoint | Autenticação | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health/` | Pública | Verifica disponibilidade da API e executa `SELECT 1` no PostgreSQL (`200` ou `503`). |
| `GET` | `/api/itens/` | Basic Auth / Sessão | Lista o inventário do usuário autenticado em JSON com totais consolidados; suporta `?q=` e `?codigo=`. |
| `GET` | `/api/itens/<codigo>/` | Basic Auth / Sessão | Consulta individual de um produto pelo código (`200` ou `404`). |
| `POST` | `/api/itens/lote/` | Basic Auth / Sessão + CSRF | Executa **Bulk Upsert** de até 500 itens por lote pela chave `(usuario, codigo)`. |
| `GET` | `/api/docs/` | Sessão | Documentação dos endpoints, exemplo `curl` dinâmico e console de teste ao vivo. |

**Regras de negócio do *Bulk Upsert* (`POST /api/itens/lote/`):**
- **Criação ou atualização automática:** códigos inéditos para o usuário são criados; códigos existentes são atualizados.
- **Modos de quantidade:**
  - `substituir`: sobrescreve a quantidade atual (ideal para sincronização com ERP).
  - `somar`: soma a quantidade enviada ao saldo existente (ideal para entrada de remessa/nota fiscal).
- **Transação e validação:** valida tipos, limites, campos obrigatórios e valores negativos item a item. No modo padrão (`"atomico": false`), processa os válidos e retorna `207 Multi-Status` detalhando os erros por índice; no modo `"atomico": true`, utiliza `transaction.atomic()` para garantir consistência tudo-ou-nada (`400 Bad Request` caso haja qualquer erro).

Exemplo de requisição externa via `curl`:

```bash
curl -X POST "https://<seu-app>.onrender.com/api/itens/lote/" \
  -u "USUARIO:SENHA" \
  -H "Content-Type: application/json" \
  -d '{
    "modo": "substituir",
    "atomico": false,
    "itens": [
      {"codigo": "PAR-001", "nome": "Parafuso M8", "quantidade": 120, "valor_unitario": 0.85},
      {"codigo": "MAR-010", "nome": "Martelo Unha", "quantidade": 15, "valor_unitario": 48.90}
    ]
  }'
```

### 5.2 Integração com API Externa — Geração de Etiquetas com QR Code

- **Serviço consumido:** **GoQR API** (`https://api.qrserver.com/v1/create-qr-code/`), consumida diretamente pelo backend Python via `urllib` em [estoque/services.py](estoque/services.py), com validação de status HTTP, tipo MIME, timeout de 8 segundos e tratamento de indisponibilidade (`QRCodeAPIError`).
- **Separação entre visualização física e dados codificados:**
  - **Impressão (`/etiqueta/<id>/`) e download PNG (`/etiqueta/<id>/qrcode/?download=1`):** exibem exclusivamente o **nome do produto**, o **código** e o **QR Code** (composição em PNG feita no servidor com Pillow, mantendo fundo branco de alto contraste).
  - **Leitura do QR Code:** ao escanear a etiqueta, são retornados os dados completos do item (nome, código, quantidade, valor unitário e valor total estocado em reais).

---

## 6. Segurança Implementada

- **Transporte e cookies:** HTTPS/TLS obrigatório no Render, `SECURE_PROXY_SSL_HEADER`, `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True` e `CSRF_TRUSTED_ORIGINS` configurado dinamicamente.
- **Proteção de credenciais:** remoção completa de senhas do código-fonte e do histórico Git; uso de `.env` local (bloqueado no `.gitignore`) e variáveis gerenciadas no Render.
- **Autenticação e CSRF:** senhas armazenadas com hash seguro do `django.contrib.auth`; endpoints da API aceitam HTTP Basic Auth para integrações externas e exigem validação CSRF explícita quando autenticados por cookie de sessão.
- **Proteção contra abuso e acesso indevido:** validação de pertencimento (`usuario=request.user`) em todas as rotas de leitura, edição, exclusão, etiqueta e API; sanitização de nomes de arquivo no cabeçalho `Content-Disposition`; limite máximo de 500 itens por lote na API.

---

## 7. Estrutura de Diretórios e Execução

```text
almoxarifado_full/
├── almoxarifado/
│   ├── settings.py          # Configurações multiambiente (local .env e Render cloud)
│   ├── urls.py              # Rotas web, PWA (/manifest.json, /sw.js, /offline/) e API (/api/...)
│   └── wsgi.py              # Ponto de entrada WSGI para o Gunicorn
├── estoque/
│   ├── models.py            # Modelos Item e Categoria (Django ORM / PostgreSQL)
│   ├── forms.py             # Formulários de cadastro de usuário e produto
│   ├── views.py             # Views web, etiquetas e endpoints PWA
│   ├── api.py               # API REST JSON e motor de Bulk Upsert
│   ├── services.py          # Integração GoQR API e geração de etiqueta PNG (Pillow)
│   └── migrations/          # Histórico de migrations do banco PostgreSQL
├── static/icons/            # Ícones PNG do PWA (180px, 192px, 512px e maskable)
├── templates/               # Templates HTML5 responsivos, sw.js e offline.html
├── build.sh                 # Script de build CI/CD executado no Render
├── render.yaml              # Infraestrutura como Código (Web Service + PostgreSQL)
├── requirements.txt         # Dependências Python de produção
├── .python-version          # Versão fixa do Python (3.12.7)
├── .env.example             # Modelo de variáveis locais sem credenciais
├── README.md                # Documentação principal do repositório
├── relatorio_infraestrutura.md  # Relatório técnico completo
└── manage.py                # Utilitário administrativo Django
```

### Execução Local (Desenvolvimento)
1. Copiar `.env.example` para `.env` e preencher as credenciais do PostgreSQL local.
2. Instalar dependências: `pip install -r requirements.txt`.
3. Aplicar migrations: `python manage.py migrate`.
4. Iniciar servidor: `python manage.py runserver`.

### Deploy em Produção (Render)
Basta conectar o repositório GitHub via **New + → Blueprint** no Render (que interpreta automaticamente [render.yaml](render.yaml)) ou realizar `git push origin main` para disparar o deploy contínuo.
