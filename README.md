# Super Estoque — Documentação Técnica e Infraestrutura em Nuvem

Sistema web e mobile (**PWA**) para controle de almoxarifado multiusuário, com gestão de inventário isolado por conta, relatórios consolidados, geração de etiquetas físicas com QR Code (via API externa) e **API REST própria de Importação e Sincronização em Lote (*Bulk Upsert*)**.

---

## 1. Visão Geral e Requisitos Atendidos

| Requisito | Solução Implementada |
| :--- | :--- |
| **Responsividade na infra** | Interface moderna e sóbria (temas claro e escuro, zero emojis, ícones vetoriais SVG), CSS Grid/Flexbox, tabelas com rolagem responsiva, breakpoints móveis (`<= 820px` e `<= 600px`) e folha de impressão dedicada (`@media print`). |
| **Versão Mobile (PWA)** | Aplicação instalável em Android, iOS e Desktop via Web App Manifest (`/manifest.json`), ícones PNG (`192x192`, `512x512`, `maskable` e `apple-touch-icon`), Service Worker (`/sw.js`), tela offline (`/offline/`) e botão **Instalar App** (`beforeinstallprompt`) sobre HTTPS. |
| **API própria + integração externa** | API REST JSON própria de **Importação e Sincronização em Lote (*Bulk Upsert*)** (`/api/itens/lote/`, `/api/itens/`, `/api/itens/<codigo>/`, `/api/health/`) com console interativo em `/api/docs/`, somada à integração com a **GoQR API** para emissão de etiquetas com QR Code. |
| **Infraestrutura Cloud (DevOps)** | Hospedagem em nuvem no modelo **PaaS (Render)** com **Infraestrutura como Código (IaC)** via `render.yaml`, banco **PostgreSQL gerenciado**, servidor WSGI **Gunicorn**, arquivos estáticos via **WhiteNoise** e CI/CD contínuo integrado ao GitHub. |

---

## 2. Arquitetura da Infraestrutura em Nuvem (Render PaaS)

A aplicação está hospedada na plataforma cloud **Render** no modelo **Platform as a Service (PaaS)**, separando o serviço de aplicação do banco de dados relacional em recursos gerenciados dentro da mesma infraestrutura.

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

### 2.1 Infraestrutura como Código (IaC) — `render.yaml`

O ambiente em nuvem é declarado no Blueprint `render.yaml`:

- **Banco de Dados Gerenciado (`super-estoque-db`):** PostgreSQL gerenciado (`databaseName: almoxarifado`, `user: almoxarifado_user`, plano `free`), com `DATABASE_URL` injetada automaticamente no serviço web e conexão criptografada via SSL em produção (`ssl_require=True`).
- **Web Service (`super-estoque`):** ambiente Python `3.12.7` (também fixado em `.python-version`), executado por `gunicorn almoxarifado.wsgi:application` com `WEB_CONCURRENCY=2` (2 workers).
- **HTTPS/TLS gerenciado:** terminação TLS automática na borda do Render com proxy reverso reconhecido via `SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')`.

### 2.2 Pipeline de Build e CI/CD

A cada push na branch `main` do GitHub, o Render dispara automaticamente um novo deploy executando `bash build.sh` (com `set -o errexit`):

1. `pip install -r requirements.txt` — instala Django, Gunicorn, psycopg2-binary, Pillow, dj-database-url e WhiteNoise.
2. `python manage.py collectstatic --no-input` — coleta todos os arquivos estáticos (incluindo `static/icons/` do PWA) para `staticfiles/`.
3. `python manage.py migrate` — aplica migrations automaticamente no PostgreSQL gerenciado.
4. Sobe a aplicação com `gunicorn almoxarifado.wsgi:application`.

### 2.3 Variáveis de Ambiente e Gestão de Segredos

Nenhuma credencial real é versionada no repositório:

| Variável | Origem em Produção | Finalidade |
| :--- | :--- | :--- |
| `DATABASE_URL` | Injetada do banco `super-estoque-db` | Connection string completa do PostgreSQL gerenciado (`dj-database-url`, `conn_max_age=600`, SSL). |
| `SECRET_KEY` | Gerada automaticamente (`generateValue: true`) | Chave criptográfica para sessões e tokens CSRF do Django. |
| `DEBUG` | `"False"` | Desativa depuração e habilita endurecimento de produção. |
| `RENDER_EXTERNAL_HOSTNAME` | Injetada automaticamente pelo Render | Alimenta `ALLOWED_HOSTS` e `CSRF_TRUSTED_ORIGINS` (`https://<host>`). |
| `PYTHON_VERSION` | `"3.12.7"` | Define o runtime Python compatível com Django 6.0.4. |
| `WEB_CONCURRENCY` | `"2"` | Número de workers simultâneos do Gunicorn. |
| `DB_*` | `.env` local (ignorado no `.gitignore`) | Credenciais exclusivas do ambiente local (modelo em `.env.example`). |

### 2.4 Arquivos Estáticos e Particularidades do Plano Free

- **WhiteNoise (`CompressedStaticFilesStorage`):** serve os arquivos estáticos coletados em `staticfiles/` diretamente pela aplicação WSGI com compressão, dispensando proxy estático externo.
- **Comportamento do Free Tier:** o Web Service hiberna após ~15 minutos de inatividade (*cold start* de ~30–50s no primeiro acesso) e o banco gratuito tem validade de 30 dias após a criação.

---

## 3. Stack Tecnológica

| Camada | Tecnologia | Função |
| :--- | :--- | :--- |
| **Linguagem Backend** | Python `3.12.7` | Regras de negócio, API REST, integração externa e geração de etiquetas. |
| **Framework Web** | Django `6.0.4` | Arquitetura MVT, ORM, migrations, autenticação, sessões e proteção CSRF. |
| **Servidor WSGI** | Gunicorn `>= 23.0.0` | Servidor HTTP de produção multi-worker. |
| **Banco de Dados** | PostgreSQL + `psycopg2-binary` | Persistência relacional multiusuário. |
| **Conexão Cloud DB** | `dj-database-url` | Parseamento de `DATABASE_URL` com SSL e `conn_max_age`. |
| **Arquivos Estáticos** | WhiteNoise | Entrega comprimida de estáticos e ícones PWA. |
| **Imagens** | Pillow (`PIL`) | Composição do PNG da etiqueta (nome + QR Code + código) e geração dos ícones do PWA. |
| **Frontend** | HTML5, CSS3, JavaScript (ES6+), SVG | Tema claro/escuro persistido, interface responsiva, ícones vetoriais e impressão limpa (`@media print`). |

---

## 4. Soluções Implementadas

### 4.1 Arquitetura e Isolamento Multiusuário
- Organização em **MVT** + camada de serviços (`estoque/services.py`) + módulo de API (`estoque/api.py`).
- Todos os itens pertencem ao usuário criador (`Item.usuario`) e todas as operações web e de API filtram por `usuario=request.user`, prevenindo acessos indevidos entre contas (**IDOR**).

### 4.2 Interface Responsiva e Tema Claro/Escuro
- Variáveis CSS (`:root` e `[data-theme="dark"]`) com detecção automática de `prefers-color-scheme`, persistência em `localStorage` e atualização dinâmica da `<meta name="theme-color">`.
- Ícones 100% vetoriais (SVG), layout fluido para mobile e desktop, e tabela responsiva.

### 4.3 Versão Mobile (PWA)
- **Manifest (`/manifest.json`):** `display: "standalone"`, `start_url: "/"`, `theme_color`, `background_color` e ícones PNG (`192x192`, `512x512` e `maskable`).
- **Service Worker (`/sw.js`):** estratégia *network-first* para navegação autenticada (garantindo dados sempre atualizados e sem mistura de cache entre sessões) com fallback automático para `/offline/`, e *cache-first* para ativos em `/static/` e `/manifest.json`.
- **Instalação:** suporte nativo a `beforeinstallprompt` (botão **Instalar App**) e meta tags iOS (`apple-touch-icon`, `apple-mobile-web-app-capable`).

---

## 5. APIs Desenvolvidas e Integradas

### 5.1 API REST Própria — Importação e Sincronização em Lote (*Bulk Upsert*)

Implementada em `estoque/api.py` com console interativo e documentação em `/api/docs/`.

| Método | Endpoint | Autenticação | Função |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health/` | Pública | Health check da API e conectividade com o PostgreSQL (`SELECT 1`). |
| `GET` | `/api/itens/` | Basic Auth / Sessão | Lista o estoque do usuário em JSON com totais consolidados (`?q=`, `?codigo=`). |
| `GET` | `/api/itens/<codigo>/` | Basic Auth / Sessão | Consulta individual de produto pelo código. |
| `POST` | `/api/itens/lote/` | Basic Auth / Sessão + CSRF | **Bulk Upsert** de até 500 itens por lote pela chave `(usuario, codigo)`. |
| `GET` | `/api/docs/` | Sessão | Documentação e console web para envio de lotes JSON em tempo real. |

- **Modos de sincronização:** `"substituir"` (sobrescreve saldo — padrão ERP) ou `"somar"` (adiciona ao saldo atual — entrada de remessa).
- **Resiliência e atomicidade:** validação item a item retornando `201` (criação), `200` (atualização/misto), `207` (sucesso parcial com detalhamento de erros) ou `400` com rollback completo quando `"atomico": true` (`transaction.atomic()`).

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

### 5.2 Integração com API Externa — Etiquetas com QR Code (GoQR API)

- Consumo server-side da **GoQR API** (`https://api.qrserver.com/v1/create-qr-code/`) em `estoque/services.py` via `urllib`, com timeout, validação de resposta e tratamento de falhas.
- **Impressão (`/etiqueta/<id>/`) e download (`/etiqueta/<id>/qrcode/?download=1`):** exibem apenas nome do produto, código e QR Code (imagem composta em PNG com Pillow).
- **Conteúdo codificado no QR Code:** ao escanear, retorna nome, código, quantidade, valor unitário e valor total estocado.

---

## 6. Segurança

- **HTTPS/TLS e cookies seguros:** `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_PROXY_SSL_HEADER` e `CSRF_TRUSTED_ORIGINS` ativos em produção.
- **Gestão de credenciais:** `.env` fora do controle de versão (`.gitignore`) e segredos gerenciados pelo Render.
- **Autenticação e controle de acesso:** hash seguro de senhas (`django.contrib.auth`), isolamento de inventário por `usuario=request.user`, HTTP Basic Auth para API externa, validação CSRF explícita em chamadas autenticadas por sessão, limite de 500 itens por lote e sanitização de nome de arquivo no download de etiquetas.

---

## 7. Como Executar Localmente

```powershell
# 1. Copie o modelo de variáveis e preencha suas credenciais do PostgreSQL local
copy .env.example .env

# 2. Instale as dependências
pip install -r requirements.txt

# 3. Aplique as migrations e inicie o servidor
python manage.py migrate
python manage.py runserver
```
