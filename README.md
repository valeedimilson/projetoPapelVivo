# Desenho Vivo AR

Aplicação **PWA educacional** que transforma desenhos feitos à mão em personagens tridimensionais animados, permitindo que o aluno aponte a câmera do smartphone para a própria folha de papel e visualize seu personagem ganhando volume e **saltando para fora do papel** em Realidade Aumentada.

---

## 1. Visão Geral da Arquitetura (Fase 1 — MVP Gratuito)

```text
projetoPapelVivo/
├── frontend/                  # React 18 + TypeScript + Vite + PWA + Three.js + MindAR
│   ├── src/
│   │   ├── components/        # Shell educacional responsivo e badges de estado
│   │   ├── features/
│   │   │   ├── camera/        # Captura fotográfica direta via getUserMedia
│   │   │   ├── drawings/      # Linha do tempo real das etapas do pipeline
│   │   │   ├── characters/    # Visualizador Three.js, fallback 2.5D e animador morfológico
│   │   │   └── augmented-reality/ # Compilador oficial .mind e sessão MindARThree
│   │   ├── hooks/             # Acompanhamento em tempo real via SSE + fallback polling
│   │   ├── pages/             # Início, Criar, Processamento, Meus, Explorar, 3D, AR e Admin
│   │   ├── services/          # Cliente REST tipado + biblioteca local do dispositivo
│   │   └── types/             # Contratos TypeScript e definições MindAR
│   └── Dockerfile
├── backend/                   # Python + FastAPI + SQLAlchemy 2.0 + Alembic + Celery
│   ├── alembic/               # Migrações versionadas do banco de dados
│   ├── app/
│   │   ├── api/               # Rotas REST, stream SSE, autenticação JWT e auditoria
│   │   ├── core/              # Configurações (.env), banco e assinatura HMAC/JWT
│   │   ├── models/            # Entidades UUID (users, projects, drawings, characters, models, etc.)
│   │   ├── providers/         # ManualGLBProvider (ativo), TripoProvider e MeshyProvider (preparados)
│   │   ├── schemas/           # Validação Pydantic v2
│   │   ├── services/          # Storage S3/Local, pipeline OpenCV/Pillow, inspetor binário GLB
│   │   └── workers/           # Filas Celery (worker-image e worker-3d)
│   ├── tests/                 # Testes automatizados de integração com Pytest
│   ├── Dockerfile
│   └── Dockerfile.worker
├── nginx/                     # Reverse proxy unificando Frontend, API e streams SSE
├── storage/                   # Armazenamento persistente separado por categoria
├── docker-compose.yml         # Orquestração completa sem dependência de GPU
└── .env.example               # Documentação de todas as variáveis de ambiente
```

---

## 2. Como Executar com Docker Compose (Recomendado para Servidor / Produção)

1. Copie o arquivo de variáveis de ambiente e defina senhas seguras:
   ```bash
   cp .env.example .env
   ```
   Ajuste obrigatoriamente `SECRET_KEY`, `ADMIN_PASSWORD` e `POSTGRES_PASSWORD` no `.env`.

2. Construa e inicie todos os serviços (`postgres`, `redis`, `api`, `worker-image`, `worker-3d`, `frontend` e `nginx`):
   ```bash
   docker compose up -d --build
   ```

3. Acesse a aplicação unificada pelo Nginx:
   - **Aplicação PWA:** `http://localhost:8080`
   - **Painel Administrativo:** `http://localhost:8080/admin`
   - **Documentação OpenAPI (Swagger):** `http://localhost:8080/api/docs`

> Os volumes `postgres_data`, `redis_data` e `storage_data` são persistentes: reiniciar os containers (`docker compose restart`) preserva integralmente desenhos, modelos `.glb`, targets `.mind` e animações.

---

## 3. Como Executar Localmente sem Docker (Desenvolvimento Rápido)

Caso o ambiente local não possua Docker instalado, o backend opera automaticamente com SQLite local em `storage/` e execução síncrona segura das tarefas Celery (`CELERY_TASK_ALWAYS_EAGER=true`):

### Backend (Terminal 1)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Frontend PWA (Terminal 2)
```powershell
cd frontend
npm install
npm run dev
```
Acesse em `https://localhost:5173` ou pelo celular na mesma rede em `https://<IP-DO-SEU-PC>:5173`.

### Atalho com 1 Comando para Testar no Celular via HTTPS (Windows)
Para gerar automaticamente os certificados TLS com o IP atual da sua rede local e subir **Backend + Frontend HTTPS** juntos:
```powershell
.\iniciar-https-celular.ps1
```
- **Arquitetura sem Mixed Content:** O celular acessa **apenas uma porta HTTPS** (`https://<SEU-IP>:5173` no modo local ou `https://<SEU-IP>:8443` no Docker/Nginx). Todas as chamadas `/api/...`, downloads de modelos `.glb`/`.mind` e streams SSE passam pelo mesmo túnel HTTPS.
- **No Chrome para Android:** Na primeira vez que abrir `https://<SEU-IP>:5173`, toque em **Avançado → Ir para `<SEU-IP>`** — o navegador ativará o `Secure Context` e liberará a câmera tanto para fotografar desenhos quanto para o MindAR.
- **Instalação opcional da CA Local (para eliminar o aviso e instalar como app PWA):** Acesse `https://<SEU-IP>:5173/desenhovivo-ca.crt` no celular e instale em *Configurações → Segurança → Criptografia e credenciais → Instalar um certificado → Certificado CA*.
- **Firewall do Windows:** Caso o celular na mesma rede Wi-Fi não alcance o PC, libere a porta `5173` uma única vez em um PowerShell como Administrador:
  ```powershell
  New-NetFirewallRule -DisplayName "Desenho Vivo AR HTTPS" -Direction Inbound -LocalPort 5173 -Protocol TCP -Action Allow
  ```

---

## 4. Variáveis de Ambiente Documentadas (`.env`)

| Variável | Descrição | Padrão (Dev) |
|---|---|---|
| `APP_NAME` | Nome exibido pela API | `Desenho Vivo AR` |
| `APP_ENV` | Ambiente (`development` / `production`) | `development` |
| `SECRET_KEY` | Chave secreta para JWT administrativo e URLs assinadas HMAC | *(definir em produção)* |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Validade do token administrativo JWT | `480` |
| `SIGNED_URL_EXPIRE_SECONDS` | Tempo de expiração das URLs temporárias de arquivos privados | `3600` |
| `ADMIN_EMAIL` | E-mail do administrador criado no bootstrap inicial | `admin@desenhovivo.edu.br` |
| `ADMIN_PASSWORD` | Senha inicial do administrador | *(definir no `.env`)* |
| `DATABASE_URL` | String SQLAlchemy (`postgresql+psycopg://...` ou `sqlite:///...`) | SQLite em dev / Postgres no Docker |
| `REDIS_URL` / `CELERY_BROKER_URL` | URLs do Redis para cache e filas de workers | `redis://redis:6379/...` |
| `CELERY_TASK_ALWAYS_EAGER` | Executa tasks no mesmo processo quando `true` (útil sem Redis) | `false` no Docker / `true` local |
| `STORAGE_BACKEND` | `local` (disco/volume) ou `s3` (Cloudflare R2 / AWS S3 / MinIO) | `local` |
| `LOCAL_STORAGE_PATH` | Caminho dos arquivos separados por pasta no modo `local` | `/app/storage` |
| `S3_ENDPOINT_URL` | Endpoint S3/Cloudflare R2 (`https://<id>.r2.cloudflarestorage.com`) | *(vazio)* |
| `S3_ACCESS_KEY_ID` / `S3_SECRET_ACCESS_KEY` | Credenciais S3/R2 | *(vazio)* |
| `S3_BUCKET_NAME` | Nome do bucket S3/R2 | `desenho-vivo-ar` |
| `MAX_IMAGE_UPLOAD_MB` | Tamanho máximo permitido para fotos de desenhos | `15` |
| `MIN_IMAGE_WIDTH` / `MIN_IMAGE_HEIGHT` | Dimensões mínimas aceitas na validação | `320` |
| `MAX_GLB_UPLOAD_MB` | Tamanho máximo de arquivo `.glb` importado | `50` |
| `DEFAULT_DRAWING_RETENTION_DAYS` | Prazo padrão de retenção dos desenhos de alunos | `90` |
| `ALLOW_EXTERNAL_AI_PROVIDERS` | Trava global de privacidade antes de qualquer envio externo | `false` |
| `TRIPO_API_KEY` / `MESHY_API_KEY` | Reservadas para Fase 3 (mantidas vazias na Fase 1 gratuita) | *(vazio)* |

---

## 5. Fluxo Completo de Demonstração (Sem Custo de API)

1. **Enviar desenho:** Acesse `/criar`, fotografe um desenho feito à mão (ou clique em *Criar Personagem Demo Completo* em `/admin` para gerar uma folha escolar pronta para impressão).
2. **Processamento automático:** O sistema valida a imagem, corrige perspectiva/iluminação com OpenCV e gera o recorte sem fundo (`segmented/`).
3. **Modelo 3D gratuito:**
   - **Opção A (Ferramenta externa gratuita):** No `/admin`, baixe o PNG recortado, gere o `.glb` gratuitamente no [Tripo Studio](https://www.tripo3d.ai/) ou [Meshy](https://www.meshy.ai/) e clique em **Importar .GLB**. O backend validará malhas, vértices, texturas, esqueleto e animações.
   - **Opção B (Preservação 100% fiel imediata):** Clique em **Gerar GLB Híbrido Fiel** no `/admin` (ou mantenha o modo `Fallback 2.5D`), preservando integralmente os traços originais da criança com volume tridimensional.
4. **Target MindAR (`.mind`):** Clique em **Compilar .mind** (ou abra diretamente `/ar/:id` — o navegador compila automaticamente o arquivo `.mind` específico daquela folha e salva no servidor).
5. **Realidade Aumentada:** Aponte a câmera para a folha impressa. O personagem é detectado sobre a folha, executa a sequência **`jump_out` (salto para fora do papel)** e responde aos controles de animação (`idle`, `walk`, `dance`, `spin`, `wave`, `jump_back`).

---

## 6. Executando Testes Automatizados

```powershell
cd backend
pytest -v
```

---

## 7. Limitações Conhecidas e Requisitos Técnicos

- **Permissão de Câmera e HTTPS:** Navegadores móveis (especialmente Chrome para Android e Safari iOS) exigem contexto seguro (`https://` ou `http://localhost`) para liberar `navigator.mediaDevices.getUserMedia` tanto na captura de fotos quanto na Realidade Aumentada. Ao acessar pelo celular via rede Wi-Fi local usando o IP do computador/servidor, utilize um túnel/certificado HTTPS (ex.: Caddy, Nginx com TLS local, Cloudflare Tunnel ou encaminhamento de porta USB `chrome://inspect`).
- **Visibilidade da Folha no MindAR:** O rastreamento MindAR Image Tracking depende de a folha de referência permanecer visível e razoavelmente iluminada no enquadramento da câmera. Quando a folha sai totalmente do campo de visão, o personagem aguarda o reenquadramento (posicionamento SLAM persistente no ambiente sem marcador exigiria evolução futura para WebXR `hit-test` / ARCore nativo planejada para a Fase 4).
- **Riqueza de Pontos de Interesse:** Desenhos muito pequenos no centro de uma folha totalmente branca têm menos pontos característicos (keypoints). Recomenda-se incentivar contornos bem marcados, colorido contrastante ou usar folhas com moldura/elementos assimétricos nos cantos.
- **Compatibilidade de Navegadores:** Testado e otimizado prioritariamente para **Google Chrome no Android** e navegadores desktop/mobile modernos com suporte a **WebGL 2**, `WebAssembly` e `getUserMedia`.
