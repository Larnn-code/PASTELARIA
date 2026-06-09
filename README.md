<div align="center">

<img src="https://img.shields.io/badge/Python-3.11%2B-6B7F59?style=flat-square&logo=python&logoColor=F5F1E8" />
<img src="https://img.shields.io/badge/Flask-3.0-8A9B6E?style=flat-square&logo=flask&logoColor=F5F1E8" />
<img src="https://img.shields.io/badge/Socket.IO-Real--time-6B7F59?style=flat-square&logo=socketdotio&logoColor=F5F1E8" />
<img src="https://img.shields.io/badge/SQLite-Local-8A9B6E?style=flat-square&logo=sqlite&logoColor=F5F1E8" />
<img src="https://img.shields.io/badge/License-MIT-F5F1E8?style=flat-square" />

<br />

<h1>PASTELIER</h1>
<p><em>Sistema de Gestão de Pedidos para Gastronomia Artesanal</em></p>

<p align="center">
  <strong>Preto · Verde Oliva · Creme</strong> — Elegância funcional para experiências gastronômicas.
</p>

</div>

---

## ✨ Visão Geral

**Pastelier** é um ecossistema completo de gestão de pedidos para restaurantes, pastelarias e bares artesanais. Desenvolvido com arquitetura moderna em **Flask**, comunicação em tempo real via **WebSocket** e interface visual imersiva, o sistema permite que clientes façam pedidos escaneando QR Codes nas mesas, enquanto cozinha, garçons, caixa e administração operam em painéis sincronizados instantaneamente.

> 🎯 Projeto concebido como case de portfólio, demonstrando domínio de backend robusto, design system coeso, UX/UI mobile-first e integração full-stack.

---

## 🖼️ Identidade Visual

| Elemento | Valor |
|----------|-------|
| **Paleta** | `#0D0D0D` · `#6B7F59` · `#7A8B69` · `#F5F1E8` · `#FDFCF7` |
| **Tipografia** | *Playfair Display* (títulos) + *Inter* (corpo) |
| **Direção** | Artesanal, elegante, orgânico com toque contemporâneo |
| **Motion** | Blobs flutuantes, glassmorphism, micro-interações |

---

## 🏗️ Arquitetura & Stack

```
┌─────────────────────────────────────────────┐
│                 CLIENTE                      │
│  (QR Code → Mobile Web → Real-time updates) │
└──────────────┬──────────────────────────────┘
               │ HTTP / WebSocket
┌──────────────▼──────────────────────────────┐
│            FLASK SERVER                      │
│  ├─ SQLAlchemy ORM (SQLite)                  │
│  ├─ Flask-Login (sessões)                   │
│  ├─ Flask-SocketIO (broadcast)              │
│  └─ Jinja2 + Design System Pastelier          │
└──────────────┬──────────────────────────────┘
               │
┌──────────────▼──────────────────────────────┐
│           PAINÉIS INTERNOS                   │
│  Cozinha │ Garçom │ Caixa │ Administrador   │
└─────────────────────────────────────────────┘
```

**Backend:** Python · Flask · SQLAlchemy · Socket.IO · Werkzeug  
**Frontend:** HTML5 · CSS3 · Vanilla JS · Jinja2 · Google Fonts  
**Infra:** SQLite (dev) · 100% server-side rendering + HTMX-like AJAX  

---

## 🚀 Funcionalidades

### 📱 Cliente (QR Code)
- Leitura de QR Code por mesa → sessão ativa
- Cardápio digital por categoria com emojis
- Adição de itens com observações
- Acompanhamento de status em tempo real
- **Chamada de garçom** com notificação sonora no painel

### 👨‍🍳 Cozinha
- Painel Kanban de pedidos (`pendente` → `preparo` → `pronto`)
- Atualização em tempo real via Socket.IO
- Filtros por status
- Impressão de comanda

### 🧑‍🍳 Garçom
- Mapa visual de mesas com indicadores de pedido/chamado
- Detalhamento de comanda por mesa
- Atendimento a chamados pendentes
- Sincronização de status de itens

### 💰 Caixa
- Fechamento de comandas com múltiplas formas de pagamento
- Comprovante de pagamento
- Relatórios por período (hoje / semana / mês)
- Análise de formas de pagamento e ticket médio

### 🛡️ Administrador
- Dashboard com métricas em tempo real
- CRUD completo de cardápio (categorias + produtos)
- Gestão de mesas e geração de QR Codes (base64)
- Gestão de usuários por perfil
- Relatórios avançados com ranking de produtos e vendas por categoria
- Logs de auditoria de atividades
- Cancelamento / reversão de pedidos

---

## 📦 Instalação

```bash
# Clone o repositório
git clone https://github.com/seuusuario/pastelier.git
cd pastelier

# Ambiente virtual (recomendado)
python -m venv venv
source venv/bin/activate  # Linux/macOS
venv\Scripts\activate   # Windows

# Instalação de dependências
pip install -r requirements.txt

# Execução
python app.py
```

Acesse `http://localhost:5000`  
O banco de dados e seed são criados automaticamente no primeiro run.

---

## 🔐 Credenciais de Demo

| Perfil | Usuário | Senha |
|--------|---------|-------|
| Administrador | `admin` | `admin123` |
| Cozinha | `cozinha` | `cozinha123` |
| Garçom | `garcom` | `garcom123` |
| Caixa | `caixa` | `caixa123` |

---

## 🎨 Destaques do Design

- **Design System próprio**: tokens de cor, tipografia e espaçamento consistentes
- **Glassmorphism**: cards com backdrop-filter para profundidade
- **Blob animations**: formas orgânicas flutuantes nos cantos (SVG + CSS keyframes)
- **Micro-interações**: hovers escalonados, skeleton states, transições suaves
- **Responsivo**: mobile-first em todas as interfaces de operação
- **Tema escuro + creme**: alternância elegante entre contextos de cliente e operação

---

## 📸 Screenshots

*(Adicione aqui screenshots dos painéis em operação)*

---

## 🛣️ Roadmap

- [ ] Migração para PostgreSQL / MySQL
- [ ] Dashboard com gráficos Chart.js
- [ ] App PWA para painéis internos
- [ ] Impressora térmica nativa (ESC/POS)
- [ ] Multi-tenant para franquias
- [ ] API REST documentada (OpenAPI)

---

## 📄 Licença

MIT — livre para estudo, modificação e uso comercial.

---

<div align="center">
  <p><em>Desenvolvido com propósito. Servido com elegância.</em></p>
  <p><strong>Pastelier</strong> 🥟</p>
</div>
