#!/usr/bin/env python3
"""
Pastelier — Sistema de Gestão de Pedidos
Aplicação principal Flask com WebSocket
Design & Concept: Artesanal · Elegante · Moderno
"""

import os
import io
import base64
import json
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, jsonify, session, send_file, abort
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, logout_user,
    login_required, current_user
)
from flask_socketio import SocketIO, emit, join_room
from werkzeug.security import generate_password_hash, check_password_hash

import qrcode
from PIL import Image

# ─── App Config ───────────────────────────────────────────────
app = Flask(__name__)
# SECRET_KEY fixa para desenvolvimento (evita invalidar sessões no auto-reload)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'pastelier-dev-secret-key-portfolio')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///pastelier.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Faça login para acessar esta área.'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# ─── Models ───────────────────────────────────────────────────

class Usuario(UserMixin, db.Model):
    __tablename__ = 'usuarios'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    username = db.Column(db.String(50), unique=True, nullable=False)
    senha_hash = db.Column(db.String(256), nullable=False)
    perfil = db.Column(db.String(20), nullable=False)  # admin, caixa, cozinha, garcom
    ativo = db.Column(db.Boolean, default=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)

    def set_senha(self, senha):
        self.senha_hash = generate_password_hash(senha)

    def check_senha(self, senha):
        return check_password_hash(self.senha_hash, senha)

class Categoria(db.Model):
    __tablename__ = 'categorias'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    ordem = db.Column(db.Integer, default=0)
    ativa = db.Column(db.Boolean, default=True)
    produtos = db.relationship('Produto', backref='categoria', lazy=True)

class Produto(db.Model):
    __tablename__ = 'produtos'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(150), nullable=False)
    descricao = db.Column(db.Text, default='')
    preco = db.Column(db.Float, nullable=False)
    categoria_id = db.Column(db.Integer, db.ForeignKey('categorias.id'), nullable=False)
    ativo = db.Column(db.Boolean, default=True)
    imagem = db.Column(db.Text, default='')  # base64 ou emoji
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)

class Mesa(db.Model):
    __tablename__ = 'mesas'
    id = db.Column(db.Integer, primary_key=True)
    numero = db.Column(db.Integer, unique=True, nullable=False)
    token = db.Column(db.String(64), unique=True, nullable=False)
    ativa = db.Column(db.Boolean, default=True)
    pedidos = db.relationship('Pedido', backref='mesa', lazy=True)

class Pedido(db.Model):
    __tablename__ = 'pedidos'
    id = db.Column(db.Integer, primary_key=True)
    mesa_id = db.Column(db.Integer, db.ForeignKey('mesas.id'), nullable=False)
    status = db.Column(db.String(20), default='aberto')  # aberto, fechado, cancelado, pago
    total = db.Column(db.Float, default=0.0)
    forma_pagamento = db.Column(db.String(30), default='')
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)
    fechado_em = db.Column(db.DateTime, nullable=True)
    itens = db.relationship('ItemPedido', backref='pedido', lazy=True)

class ItemPedido(db.Model):
    __tablename__ = 'itens_pedido'
    id = db.Column(db.Integer, primary_key=True)
    pedido_id = db.Column(db.Integer, db.ForeignKey('pedidos.id'), nullable=False)
    produto_id = db.Column(db.Integer, db.ForeignKey('produtos.id'), nullable=False)
    quantidade = db.Column(db.Integer, default=1)
    observacao = db.Column(db.Text, default='')
    status = db.Column(db.String(20), default='pendente')  # pendente, preparo, pronto, entregue
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)
    produto = db.relationship('Produto')

class ChamadoGarcom(db.Model):
    __tablename__ = 'chamados_garcom'
    id = db.Column(db.Integer, primary_key=True)
    mesa_id = db.Column(db.Integer, db.ForeignKey('mesas.id'), nullable=False)
    status = db.Column(db.String(20), default='pendente')  # pendente, atendido
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)
    atendido_em = db.Column(db.DateTime, nullable=True)
    mesa = db.relationship('Mesa')

class LogAtividade(db.Model):
    __tablename__ = 'logs'
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, nullable=True)
    acao = db.Column(db.String(200), nullable=False)
    detalhes = db.Column(db.Text, default='')
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)

# ─── Login Manager ────────────────────────────────────────────

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(Usuario, int(user_id))

# ─── Decorators ───────────────────────────────────────────────

def perfil_required(*perfis):
    def decorator(f):
        @wraps(f)
        @login_required
        def decorated_function(*args, **kwargs):
            if current_user.perfil not in perfis:
                flash('Acesso não autorizado.', 'danger')
                return redirect(url_for('login'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def registrar_log(acao, detalhes='', usuario_id=None):
    log = LogAtividade(
        usuario_id=usuario_id or (current_user.id if current_user and current_user.is_authenticated else None),
        acao=acao,
        detalhes=detalhes
    )
    db.session.add(log)
    db.session.commit()

# ─── Routes: Auth ─────────────────────────────────────────────

@app.route('/')
def index():
    if current_user.is_authenticated:
        redir = {
            'admin': 'admin_dashboard',
            'cozinha': 'cozinha_painel',
            'garcom': 'garcom_painel',
            'caixa': 'caixa_painel'
        }
        return redirect(url_for(redir.get(current_user.perfil, 'login')))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        senha = request.form.get('senha', '')
        user = Usuario.query.filter_by(username=username).first()
        if user and user.ativo and user.check_senha(senha):
            login_user(user)
            registrar_log('Login', f'Usuário {user.nome} logou')
            redir = {
                'admin': 'admin_dashboard',
                'cozinha': 'cozinha_painel',
                'garcom': 'garcom_painel',
                'caixa': 'caixa_painel'
            }
            return redirect(url_for(redir.get(user.perfil, 'index')))
        flash('Usuário ou senha inválidos.', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    registrar_log('Logout', f'Usuário {current_user.nome} saiu')
    logout_user()
    return redirect(url_for('login'))

# ─── Routes: Cliente (QR Code) ───────────────────────────────

@app.route('/mesa/<token>')
def cliente_mesa(token):
    mesa = Mesa.query.filter_by(token=token, ativa=True).first_or_404()
    session['mesa_id'] = mesa.id
    session['mesa_token'] = token

    # Pegar ou criar pedido aberto
    pedido = Pedido.query.filter_by(mesa_id=mesa.id, status='aberto').first()
    if not pedido:
        pedido = Pedido(mesa_id=mesa.id, status='aberto')
        db.session.add(pedido)
        db.session.commit()

    categorias = Categoria.query.filter_by(ativa=True).order_by(Categoria.ordem).all()
    return render_template('cliente/cardapio.html', mesa=mesa, pedido=pedido, categorias=categorias)

@app.route('/api/cliente/adicionar', methods=['POST'])
def cliente_adicionar_item():
    mesa_id = session.get('mesa_id')
    if not mesa_id:
        return jsonify({'error': 'Sessão inválida'}), 403

    data = request.get_json()
    produto_id = data.get('produto_id')
    quantidade = data.get('quantidade', 1)
    observacao = data.get('observacao', '')

    produto = db.session.get(Produto, produto_id)
    if not produto or not produto.ativo:
        return jsonify({'error': 'Produto não encontrado'}), 404

    pedido = Pedido.query.filter_by(mesa_id=mesa_id, status='aberto').first()
    if not pedido:
        pedido = Pedido(mesa_id=mesa_id, status='aberto')
        db.session.add(pedido)
        db.session.commit()

    item = ItemPedido(
        pedido_id=pedido.id,
        produto_id=produto_id,
        quantidade=quantidade,
        observacao=observacao,
        status='pendente'
    )
    db.session.add(item)

    # Atualiza total
    pedido.total = sum(
        i.produto.preco * i.quantidade for i in pedido.itens
    )
    db.session.commit()

    # Notify kitchen and waiters
    mesa = db.session.get(Mesa, mesa_id)
    socketio.emit('novo_item', {
        'pedido_id': pedido.id,
        'mesa': mesa.numero,
        'produto': produto.nome,
        'quantidade': quantidade,
        'observacao': observacao,
        'item_id': item.id
    }, room='cozinha')
    socketio.emit('atualizar_pedidos', {}, room='garcom')

    return jsonify({
        'success': True,
        'item_id': item.id,
        'total': pedido.total
    })

@app.route('/api/cliente/pedido')
def cliente_pedido():
    mesa_id = session.get('mesa_id')
    if not mesa_id:
        return jsonify({'error': 'Sessão inválida'}), 403

    pedido = Pedido.query.filter_by(mesa_id=mesa_id, status='aberto').first()
    if not pedido:
        return jsonify({'itens': [], 'total': 0})

    itens = []
    for item in pedido.itens:
        itens.append({
            'id': item.id,
            'produto': item.produto.nome,
            'quantidade': item.quantidade,
            'preco': item.produto.preco,
            'subtotal': item.produto.preco * item.quantidade,
            'observacao': item.observacao,
            'status': item.status
        })

    return jsonify({'itens': itens, 'total': pedido.total, 'pedido_id': pedido.id})

@app.route('/api/cliente/chamar_garcom', methods=['POST'])
def cliente_chamar_garcom():
    mesa_id = session.get('mesa_id')
    if not mesa_id:
        return jsonify({'error': 'Sessão inválida'}), 403

    # Check if there is already an active call
    chamado_ativo = ChamadoGarcom.query.filter_by(mesa_id=mesa_id, status='pendente').first()
    if chamado_ativo:
        return jsonify({'success': True, 'message': 'Garçom já foi chamado!'})

    chamado = ChamadoGarcom(mesa_id=mesa_id, status='pendente')
    db.session.add(chamado)
    db.session.commit()

    mesa = db.session.get(Mesa, mesa_id)
    socketio.emit('chamado_garcom', {
        'chamado_id': chamado.id,
        'mesa': mesa.numero,
        'hora': chamado.criado_em.strftime('%H:%M')
    }, room='garcom')

    # Play sound on garcom panel
    socketio.emit('alerta_sonoro', {}, room='garcom')

    return jsonify({'success': True, 'message': 'Garçom chamado com sucesso!'})

# ─── Routes: Cozinha ─────────────────────────────────────────

@app.route('/cozinha')
@perfil_required('cozinha', 'admin')
def cozinha_painel():
    return render_template('cozinha/painel.html')

@app.route('/api/cozinha/pedidos')
@perfil_required('cozinha', 'admin')
def cozinha_pedidos():
    filtro_status = request.args.get('status', 'todos')
    pedidos = Pedido.query.filter_by(status='aberto').order_by(Pedido.criado_em.asc()).all()

    result = []
    for pedido in pedidos:
        itens = []
        for item in pedido.itens:
            if filtro_status == 'todos' or item.status == filtro_status:
                itens.append({
                    'id': item.id,
                    'produto': item.produto.nome,
                    'quantidade': item.quantidade,
                    'observacao': item.observacao,
                    'status': item.status,
                    'hora': item.criado_em.strftime('%H:%M')
                })
        if itens:
            result.append({
                'pedido_id': pedido.id,
                'mesa': pedido.mesa.numero,
                'hora': pedido.criado_em.strftime('%H:%M'),
                'itens': itens
            })

    return jsonify(result)

@app.route('/api/cozinha/status_item', methods=['POST'])
@perfil_required('cozinha', 'admin')
def cozinha_status_item():
    data = request.get_json()
    item_id = data.get('item_id')
    novo_status = data.get('status')

    item = db.session.get(ItemPedido, item_id)
    if not item:
        return jsonify({'error': 'Item não encontrado'}), 404

    item.status = novo_status
    db.session.commit()

    registrar_log('Status Item', f'Item {item.id} ({item.produto.nome}) -> {novo_status}')

    mesa = item.pedido.mesa
    socketio.emit('item_atualizado', {
        'item_id': item.id,
        'status': novo_status,
        'mesa': mesa.numero,
        'produto': item.produto.nome
    }, room='garcom')
    socketio.emit('item_atualizado', {
        'item_id': item.id,
        'status': novo_status,
    }, room=f'mesa_{mesa.id}')

    return jsonify({'success': True})

# ─── Routes: Garçom ──────────────────────────────────────────

@app.route('/garcom')
@perfil_required('garcom', 'admin')
def garcom_painel():
    return render_template('garcom/painel.html')

@app.route('/api/garcom/mesas')
@perfil_required('garcom', 'admin')
def garcom_mesas():
    mesas = Mesa.query.filter_by(ativa=True).order_by(Mesa.numero).all()
    result = []
    for mesa in mesas:
        pedido_aberto = Pedido.query.filter_by(mesa_id=mesa.id, status='aberto').first()
        chamado = ChamadoGarcom.query.filter_by(mesa_id=mesa.id, status='pendente').first()
        result.append({
            'id': mesa.id,
            'numero': mesa.numero,
            'tem_pedido': pedido_aberto is not None,
            'total': pedido_aberto.total if pedido_aberto else 0,
            'qtd_itens': len(pedido_aberto.itens) if pedido_aberto else 0,
            'chamado': chamado is not None,
            'chamado_id': chamado.id if chamado else None,
            'chamado_hora': chamado.criado_em.strftime('%H:%M') if chamado else None
        })
    return jsonify(result)

@app.route('/api/garcom/atender_chamado', methods=['POST'])
@perfil_required('garcom', 'admin')
def garcom_atender_chamado():
    data = request.get_json()
    chamado_id = data.get('chamado_id')
    chamado = db.session.get(ChamadoGarcom, chamado_id)
    if not chamado:
        return jsonify({'error': 'Chamado não encontrado'}), 404
    chamado.status = 'atendido'
    chamado.atendido_em = datetime.utcnow()
    db.session.commit()
    registrar_log('Chamado Atendido', f'Mesa {chamado.mesa.numero}')
    return jsonify({'success': True})

@app.route('/api/garcom/pedido_mesa/<int:mesa_id>')
@perfil_required('garcom', 'admin')
def garcom_pedido_mesa(mesa_id):
    pedido = Pedido.query.filter_by(mesa_id=mesa_id, status='aberto').first()
    if not pedido:
        return jsonify({'itens': [], 'total': 0})
    itens = []
    for item in pedido.itens:
        itens.append({
            'id': item.id,
            'produto': item.produto.nome,
            'quantidade': item.quantidade,
            'observacao': item.observacao,
            'status': item.status,
            'hora': item.criado_em.strftime('%H:%M')
        })
    return jsonify({'itens': itens, 'total': pedido.total, 'pedido_id': pedido.id})

# ─── Routes: Caixa ───────────────────────────────────────────

@app.route('/caixa')
@perfil_required('caixa', 'admin')
def caixa_painel():
    return render_template('caixa/painel.html')

@app.route('/api/caixa/comandas')
@perfil_required('caixa', 'admin')
def caixa_comandas():
    pedidos = Pedido.query.filter(Pedido.status.in_(['aberto'])).order_by(Pedido.criado_em.asc()).all()
    result = []
    for p in pedidos:
        # Recalculate total
        total = sum(i.produto.preco * i.quantidade for i in p.itens)
        itens = []
        for item in p.itens:
            itens.append({
                'id': item.id,
                'produto': item.produto.nome,
                'quantidade': item.quantidade,
                'preco_unit': item.produto.preco,
                'subtotal': item.produto.preco * item.quantidade,
                'observacao': item.observacao,
                'status': item.status
            })
        result.append({
            'pedido_id': p.id,
            'mesa': p.mesa.numero,
            'hora': p.criado_em.strftime('%H:%M'),
            'total': total,
            'itens': itens
        })
    return jsonify(result)

@app.route('/api/caixa/fechar_comanda', methods=['POST'])
@perfil_required('caixa', 'admin')
def caixa_fechar_comanda():
    data = request.get_json()
    pedido_id = data.get('pedido_id')
    forma_pagamento = data.get('forma_pagamento', 'dinheiro')

    pedido = db.session.get(Pedido, pedido_id)
    if not pedido:
        return jsonify({'error': 'Pedido não encontrado'}), 404

    total = sum(i.produto.preco * i.quantidade for i in pedido.itens)
    pedido.total = total
    pedido.status = 'pago'
    pedido.forma_pagamento = forma_pagamento
    pedido.fechado_em = datetime.utcnow()
    db.session.commit()

    registrar_log('Comanda Fechada', f'Pedido #{pedido.id} Mesa {pedido.mesa.numero} - R${total:.2f} ({forma_pagamento})')

    socketio.emit('comanda_fechada', {
        'pedido_id': pedido.id,
        'mesa': pedido.mesa.numero
    }, room=f'mesa_{pedido.mesa_id}')

    return jsonify({'success': True, 'total': total})

@app.route('/api/caixa/relatorio')
@perfil_required('caixa', 'admin')
def caixa_relatorio():
    periodo = request.args.get('periodo', 'hoje')
    hoje = datetime.utcnow().date()

    if periodo == 'hoje':
        inicio = datetime.combine(hoje, datetime.min.time())
        fim = datetime.combine(hoje, datetime.max.time())
    elif periodo == 'semana':
        inicio = datetime.combine(hoje - timedelta(days=hoje.weekday()), datetime.min.time())
        fim = datetime.combine(hoje, datetime.max.time())
    elif periodo == 'mes':
        inicio = datetime.combine(hoje.replace(day=1), datetime.min.time())
        fim = datetime.combine(hoje, datetime.max.time())
    else:
        inicio = datetime.combine(hoje, datetime.min.time())
        fim = datetime.combine(hoje, datetime.max.time())

    pedidos = Pedido.query.filter(
        Pedido.status == 'pago',
        Pedido.fechado_em >= inicio,
        Pedido.fechado_em <= fim
    ).all()

    total_vendas = sum(p.total for p in pedidos)
    total_pedidos = len(pedidos)

    formas = {}
    for p in pedidos:
        fp = p.forma_pagamento or 'N/A'
        formas[fp] = formas.get(fp, 0) + p.total

    # Produtos mais vendidos
    from sqlalchemy import func
    top_produtos = db.session.query(
        Produto.nome,
        func.sum(ItemPedido.quantidade).label('total_qty')
    ).join(ItemPedido, ItemPedido.produto_id == Produto.id
    ).join(Pedido, Pedido.id == ItemPedido.pedido_id
    ).filter(
        Pedido.status == 'pago',
        Pedido.fechado_em >= inicio,
        Pedido.fechado_em <= fim
    ).group_by(Produto.nome
    ).order_by(func.sum(ItemPedido.quantidade).desc()
    ).limit(10).all()

    return jsonify({
        'total_vendas': total_vendas,
        'total_pedidos': total_pedidos,
        'formas_pagamento': formas,
        'top_produtos': [{'nome': p[0], 'quantidade': p[1]} for p in top_produtos],
        'periodo': periodo
    })

# ─── Routes: Admin ───────────────────────────────────────────

@app.route('/admin')
@perfil_required('admin')
def admin_dashboard():
    # Dashboard metrics
    total_mesas = Mesa.query.filter_by(ativa=True).count()
    pedidos_abertos = Pedido.query.filter_by(status='aberto').count()
    hoje = datetime.utcnow().date()
    inicio_dia = datetime.combine(hoje, datetime.min.time())
    pedidos_hoje = Pedido.query.filter(
        Pedido.status == 'pago',
        Pedido.fechado_em >= inicio_dia
    ).all()
    vendas_hoje = sum(p.total for p in pedidos_hoje)
    total_produtos = Produto.query.filter_by(ativo=True).count()

    return render_template('admin/dashboard.html',
        total_mesas=total_mesas,
        pedidos_abertos=pedidos_abertos,
        vendas_hoje=vendas_hoje,
        total_pedidos_hoje=len(pedidos_hoje),
        total_produtos=total_produtos
    )

# Admin - Cardápio
@app.route('/admin/cardapio')
@perfil_required('admin')
def admin_cardapio():
    categorias = Categoria.query.order_by(Categoria.ordem).all()
    return render_template('admin/cardapio.html', categorias=categorias)

@app.route('/admin/cardapio/categoria', methods=['POST'])
@perfil_required('admin')
def admin_add_categoria():
    nome = request.form.get('nome', '').strip()
    ordem = request.form.get('ordem', 0, type=int)
    if nome:
        cat = Categoria(nome=nome, ordem=ordem)
        db.session.add(cat)
        db.session.commit()
        registrar_log('Categoria criada', nome)
        flash(f'Categoria "{nome}" criada!', 'success')
    return redirect(url_for('admin_cardapio'))

@app.route('/admin/cardapio/categoria/<int:cat_id>/editar', methods=['POST'])
@perfil_required('admin')
def admin_edit_categoria(cat_id):
    cat = db.session.get(Categoria, cat_id)
    if cat:
        cat.nome = request.form.get('nome', cat.nome).strip()
        cat.ordem = request.form.get('ordem', cat.ordem, type=int)
        cat.ativa = 'ativa' in request.form
        db.session.commit()
        registrar_log('Categoria editada', cat.nome)
        flash(f'Categoria "{cat.nome}" atualizada!', 'success')
    return redirect(url_for('admin_cardapio'))

@app.route('/admin/cardapio/categoria/<int:cat_id>/excluir', methods=['POST'])
@perfil_required('admin')
def admin_del_categoria(cat_id):
    cat = db.session.get(Categoria, cat_id)
    if cat:
        registrar_log('Categoria excluída', cat.nome)
        db.session.delete(cat)
        db.session.commit()
        flash('Categoria excluída!', 'success')
    return redirect(url_for('admin_cardapio'))

@app.route('/admin/cardapio/produto', methods=['POST'])
@perfil_required('admin')
def admin_add_produto():
    nome = request.form.get('nome', '').strip()
    descricao = request.form.get('descricao', '').strip()
    preco = request.form.get('preco', 0, type=float)
    categoria_id = request.form.get('categoria_id', 0, type=int)
    imagem = request.form.get('imagem', '').strip()

    if nome and preco > 0 and categoria_id:
        prod = Produto(
            nome=nome, descricao=descricao, preco=preco,
            categoria_id=categoria_id, imagem=imagem
        )
        db.session.add(prod)
        db.session.commit()
        registrar_log('Produto criado', f'{nome} - R${preco:.2f}')
        flash(f'Produto "{nome}" adicionado!', 'success')
    else:
        flash('Preencha todos os campos obrigatórios.', 'danger')
    return redirect(url_for('admin_cardapio'))

@app.route('/admin/cardapio/produto/<int:prod_id>/editar', methods=['POST'])
@perfil_required('admin')
def admin_edit_produto(prod_id):
    prod = db.session.get(Produto, prod_id)
    if prod:
        prod.nome = request.form.get('nome', prod.nome).strip()
        prod.descricao = request.form.get('descricao', prod.descricao).strip()
        prod.preco = request.form.get('preco', prod.preco, type=float)
        prod.categoria_id = request.form.get('categoria_id', prod.categoria_id, type=int)
        prod.imagem = request.form.get('imagem', prod.imagem).strip()
        prod.ativo = 'ativo' in request.form
        db.session.commit()
        registrar_log('Produto editado', prod.nome)
        flash(f'Produto "{prod.nome}" atualizado!', 'success')
    return redirect(url_for('admin_cardapio'))

@app.route('/admin/cardapio/produto/<int:prod_id>/excluir', methods=['POST'])
@perfil_required('admin')
def admin_del_produto(prod_id):
    prod = db.session.get(Produto, prod_id)
    if prod:
        registrar_log('Produto excluído', prod.nome)
        db.session.delete(prod)
        db.session.commit()
        flash('Produto excluído!', 'success')
    return redirect(url_for('admin_cardapio'))

@app.route('/admin/cardapio/produto/<int:prod_id>/toggle', methods=['POST'])
@perfil_required('admin')
def admin_toggle_produto(prod_id):
    prod = db.session.get(Produto, prod_id)
    if prod:
        prod.ativo = not prod.ativo
        db.session.commit()
        status = 'ativado' if prod.ativo else 'desativado'
        registrar_log(f'Produto {status}', prod.nome)
    return jsonify({'success': True, 'ativo': prod.ativo})

# Admin - Mesas & QR Codes
@app.route('/admin/mesas')
@perfil_required('admin')
def admin_mesas():
    mesas = Mesa.query.order_by(Mesa.numero).all()
    return render_template('admin/mesas.html', mesas=mesas)

@app.route('/admin/mesas/criar', methods=['POST'])
@perfil_required('admin')
def admin_criar_mesa():
    numero = request.form.get('numero', 0, type=int)
    if numero > 0:
        existing = Mesa.query.filter_by(numero=numero).first()
        if existing:
            flash(f'Mesa {numero} já existe!', 'danger')
        else:
            token = secrets.token_urlsafe(16)
            mesa = Mesa(numero=numero, token=token)
            db.session.add(mesa)
            db.session.commit()
            registrar_log('Mesa criada', f'Mesa {numero}')
            flash(f'Mesa {numero} criada com sucesso!', 'success')
    return redirect(url_for('admin_mesas'))

@app.route('/admin/mesas/criar_lote', methods=['POST'])
@perfil_required('admin')
def admin_criar_mesas_lote():
    de = request.form.get('de', 1, type=int)
    ate = request.form.get('ate', 10, type=int)
    count = 0
    for n in range(de, ate + 1):
        existing = Mesa.query.filter_by(numero=n).first()
        if not existing:
            token = secrets.token_urlsafe(16)
            mesa = Mesa(numero=n, token=token)
            db.session.add(mesa)
            count += 1
    db.session.commit()
    registrar_log('Mesas em lote', f'Criadas {count} mesas ({de} a {ate})')
    flash(f'{count} mesas criadas!', 'success')
    return redirect(url_for('admin_mesas'))

@app.route('/admin/mesas/<int:mesa_id>/qrcode')
@perfil_required('admin')
def admin_qrcode(mesa_id):
    mesa = db.session.get(Mesa, mesa_id)
    if not mesa:
        abort(404)
    base_url = request.host_url.rstrip('/')
    url = f'{base_url}/mesa/{mesa.token}'

    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#7A8B69", back_color="#F5F1E8")

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    b64 = base64.b64encode(buf.read()).decode()

    return jsonify({
        'qrcode': f'data:image/png;base64,{b64}',
        'url': url,
        'mesa': mesa.numero
    })

@app.route('/admin/mesas/<int:mesa_id>/qrcode_print')
@perfil_required('admin')
def admin_qrcode_print(mesa_id):
    mesa = db.session.get(Mesa, mesa_id)
    if not mesa:
        abort(404)
    base_url = request.host_url.rstrip('/')
    url = f'{base_url}/mesa/{mesa.token}'

    qr = qrcode.QRCode(version=1, box_size=12, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#7A8B69", back_color="#F5F1E8")

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    b64 = base64.b64encode(buf.read()).decode()

    return render_template('admin/qrcode_print.html', mesa=mesa, qrcode_b64=b64, url=url)

@app.route('/admin/mesas/<int:mesa_id>/toggle', methods=['POST'])
@perfil_required('admin')
def admin_toggle_mesa(mesa_id):
    mesa = db.session.get(Mesa, mesa_id)
    if mesa:
        mesa.ativa = not mesa.ativa
        db.session.commit()
    return jsonify({'success': True, 'ativa': mesa.ativa})

# Admin - Usuários
@app.route('/admin/usuarios')
@perfil_required('admin')
def admin_usuarios():
    usuarios = Usuario.query.order_by(Usuario.nome).all()
    return render_template('admin/usuarios.html', usuarios=usuarios)

@app.route('/admin/usuarios/criar', methods=['POST'])
@perfil_required('admin')
def admin_criar_usuario():
    nome = request.form.get('nome', '').strip()
    username = request.form.get('username', '').strip()
    senha = request.form.get('senha', '')
    perfil = request.form.get('perfil', 'garcom')

    if nome and username and senha:
        existing = Usuario.query.filter_by(username=username).first()
        if existing:
            flash(f'Username "{username}" já existe!', 'danger')
        else:
            user = Usuario(nome=nome, username=username, perfil=perfil)
            user.set_senha(senha)
            db.session.add(user)
            db.session.commit()
            registrar_log('Usuário criado', f'{nome} ({perfil})')
            flash(f'Usuário "{nome}" criado!', 'success')
    else:
        flash('Preencha todos os campos.', 'danger')
    return redirect(url_for('admin_usuarios'))

@app.route('/admin/usuarios/<int:user_id>/editar', methods=['POST'])
@perfil_required('admin')
def admin_edit_usuario(user_id):
    user = db.session.get(Usuario, user_id)
    if user:
        user.nome = request.form.get('nome', user.nome).strip()
        user.perfil = request.form.get('perfil', user.perfil)
        user.ativo = 'ativo' in request.form
        nova_senha = request.form.get('senha', '').strip()
        if nova_senha:
            user.set_senha(nova_senha)
        db.session.commit()
        registrar_log('Usuário editado', user.nome)
        flash(f'Usuário "{user.nome}" atualizado!', 'success')
    return redirect(url_for('admin_usuarios'))

@app.route('/admin/usuarios/<int:user_id>/excluir', methods=['POST'])
@perfil_required('admin')
def admin_del_usuario(user_id):
    user = db.session.get(Usuario, user_id)
    if user and user.id != current_user.id:
        registrar_log('Usuário excluído', user.nome)
        db.session.delete(user)
        db.session.commit()
        flash('Usuário excluído!', 'success')
    else:
        flash('Não é possível excluir seu próprio usuário.', 'danger')
    return redirect(url_for('admin_usuarios'))

# Admin - Pedidos
@app.route('/admin/pedidos')
@perfil_required('admin')
def admin_pedidos():
    return render_template('admin/pedidos.html')

@app.route('/api/admin/pedidos')
@perfil_required('admin')
def api_admin_pedidos():
    status_filter = request.args.get('status', 'todos')
    query = Pedido.query.order_by(Pedido.criado_em.desc())
    if status_filter != 'todos':
        query = query.filter_by(status=status_filter)
    pedidos = query.limit(100).all()

    result = []
    for p in pedidos:
        itens = []
        for item in p.itens:
            itens.append({
                'id': item.id,
                'produto': item.produto.nome,
                'quantidade': item.quantidade,
                'preco_unit': item.produto.preco,
                'subtotal': item.produto.preco * item.quantidade,
                'observacao': item.observacao,
                'status': item.status
            })
        total = sum(i.produto.preco * i.quantidade for i in p.itens)
        result.append({
            'pedido_id': p.id,
            'mesa': p.mesa.numero,
            'status': p.status,
            'total': total,
            'forma_pagamento': p.forma_pagamento,
            'criado_em': p.criado_em.strftime('%d/%m/%Y %H:%M'),
            'fechado_em': p.fechado_em.strftime('%d/%m/%Y %H:%M') if p.fechado_em else '',
            'itens': itens
        })
    return jsonify(result)

@app.route('/api/admin/cancelar_pedido', methods=['POST'])
@perfil_required('admin')
def admin_cancelar_pedido():
    data = request.get_json()
    pedido_id = data.get('pedido_id')
    pedido = db.session.get(Pedido, pedido_id)
    if not pedido:
        return jsonify({'error': 'Pedido não encontrado'}), 404
    pedido.status = 'cancelado'
    pedido.fechado_em = datetime.utcnow()
    db.session.commit()
    registrar_log('Pedido cancelado', f'Pedido #{pedido.id} Mesa {pedido.mesa.numero}')
    return jsonify({'success': True})

@app.route('/api/admin/reverter_pedido', methods=['POST'])
@perfil_required('admin')
def admin_reverter_pedido():
    data = request.get_json()
    pedido_id = data.get('pedido_id')
    pedido = db.session.get(Pedido, pedido_id)
    if not pedido:
        return jsonify({'error': 'Pedido não encontrado'}), 404
    pedido.status = 'aberto'
    pedido.fechado_em = None
    pedido.forma_pagamento = ''
    db.session.commit()
    registrar_log('Pedido revertido', f'Pedido #{pedido.id} Mesa {pedido.mesa.numero}')
    return jsonify({'success': True})

# Admin - Relatórios
@app.route('/admin/relatorios')
@perfil_required('admin')
def admin_relatorios():
    return render_template('admin/relatorios.html')

@app.route('/api/admin/relatorio_avancado')
@perfil_required('admin')
def api_admin_relatorio():
    data_inicio = request.args.get('inicio', '')
    data_fim = request.args.get('fim', '')

    hoje = datetime.utcnow().date()
    if data_inicio:
        inicio = datetime.strptime(data_inicio, '%Y-%m-%d')
    else:
        inicio = datetime.combine(hoje, datetime.min.time())
    if data_fim:
        fim = datetime.strptime(data_fim, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
    else:
        fim = datetime.combine(hoje, datetime.max.time())

    pedidos_pagos = Pedido.query.filter(
        Pedido.status == 'pago',
        Pedido.fechado_em >= inicio,
        Pedido.fechado_em <= fim
    ).all()

    total_vendas = sum(p.total for p in pedidos_pagos)
    total_pedidos = len(pedidos_pagos)
    ticket_medio = total_vendas / total_pedidos if total_pedidos > 0 else 0

    formas = {}
    for p in pedidos_pagos:
        fp = p.forma_pagamento or 'N/A'
        formas[fp] = formas.get(fp, 0) + p.total

    # Vendas por dia
    vendas_dia = {}
    for p in pedidos_pagos:
        dia = p.fechado_em.strftime('%d/%m')
        vendas_dia[dia] = vendas_dia.get(dia, 0) + p.total

    from sqlalchemy import func
    top_produtos = db.session.query(
        Produto.nome,
        func.sum(ItemPedido.quantidade).label('total_qty'),
        func.sum(ItemPedido.quantidade * Produto.preco).label('total_valor')
    ).join(ItemPedido, ItemPedido.produto_id == Produto.id
    ).join(Pedido, Pedido.id == ItemPedido.pedido_id
    ).filter(Pedido.status == 'pago', Pedido.fechado_em >= inicio, Pedido.fechado_em <= fim
    ).group_by(Produto.nome
    ).order_by(func.sum(ItemPedido.quantidade).desc()
    ).limit(15).all()

    # Vendas por categoria
    vendas_cat = db.session.query(
        Categoria.nome,
        func.sum(ItemPedido.quantidade * Produto.preco).label('total_valor')
    ).join(Produto, Produto.categoria_id == Categoria.id
    ).join(ItemPedido, ItemPedido.produto_id == Produto.id
    ).join(Pedido, Pedido.id == ItemPedido.pedido_id
    ).filter(Pedido.status == 'pago', Pedido.fechado_em >= inicio, Pedido.fechado_em <= fim
    ).group_by(Categoria.nome
    ).order_by(func.sum(ItemPedido.quantidade * Produto.preco).desc()
    ).all()

    return jsonify({
        'total_vendas': total_vendas,
        'total_pedidos': total_pedidos,
        'ticket_medio': ticket_medio,
        'formas_pagamento': formas,
        'vendas_dia': vendas_dia,
        'top_produtos': [{'nome': p[0], 'quantidade': int(p[1]), 'valor': float(p[2])} for p in top_produtos],
        'vendas_categoria': [{'nome': c[0], 'valor': float(c[1])} for c in vendas_cat]
    })

# Admin - Logs
@app.route('/admin/logs')
@perfil_required('admin')
def admin_logs():
    logs = LogAtividade.query.order_by(LogAtividade.criado_em.desc()).limit(200).all()
    return render_template('admin/logs.html', logs=logs)

# ─── WebSocket Events ────────────────────────────────────────

@socketio.on('join')
def on_join(data):
    room = data.get('room', '')
    join_room(room)

@socketio.on('connect')
def on_connect():
    pass

# ─── Impressão de comanda ────────────────────────────────────
@app.route('/api/cozinha/imprimir/<int:pedido_id>')
@perfil_required('cozinha', 'admin')
def imprimir_comanda(pedido_id):
    pedido = db.session.get(Pedido, pedido_id)
    if not pedido:
        return jsonify({'error': 'Pedido não encontrado'}), 404

    itens = []
    for item in pedido.itens:
        itens.append({
            'produto': item.produto.nome,
            'quantidade': item.quantidade,
            'observacao': item.observacao
        })

    return render_template('cozinha/imprimir.html',
        pedido=pedido,
        mesa=pedido.mesa,
        itens=itens
    )

# ─── Comprovante do caixa ───────────────────────────────────
@app.route('/api/caixa/comprovante/<int:pedido_id>')
@perfil_required('caixa', 'admin')
def caixa_comprovante(pedido_id):
    pedido = db.session.get(Pedido, pedido_id)
    if not pedido:
        abort(404)
    itens = []
    for item in pedido.itens:
        itens.append({
            'produto': item.produto.nome,
            'quantidade': item.quantidade,
            'preco_unit': item.produto.preco,
            'subtotal': item.produto.preco * item.quantidade
        })
    return render_template('caixa/comprovante.html', pedido=pedido, itens=itens)

# ─── Init DB + Seed Data ─────────────────────────────────────

def seed_database():
    """Popula o banco de dados com dados iniciais do cardápio"""

    # Admin user
    if not Usuario.query.filter_by(username='admin').first():
        admin = Usuario(nome='Administrador', username='admin', perfil='admin')
        admin.set_senha('admin123')
        db.session.add(admin)

    # Demo users
    demo_users = [
        ('Cozinheiro', 'cozinha', 'cozinha', 'cozinha123'),
        ('Garçom João', 'garcom', 'garcom', 'garcom123'),
        ('Caixa Maria', 'caixa', 'caixa', 'caixa123'),
    ]
    for nome, username, perfil, senha in demo_users:
        if not Usuario.query.filter_by(username=username).first():
            u = Usuario(nome=nome, username=username, perfil=perfil)
            u.set_senha(senha)
            db.session.add(u)

    db.session.commit()

    # Categories and Products
    if Categoria.query.count() > 0:
        return

    cardapio = {
        'Pastéis Salgados': {
            'ordem': 1,
            'emoji': '🥟',
            'produtos': [
                ('Bacalhau', 20.50, 'Pastel de bacalhau'),
                ('Brócolis com catupiry', 18.00, 'Pastel de brócolis com catupiry'),
                ('Brócolis com queijo e bacon', 19.50, 'Brócolis, queijo e bacon'),
                ('Calabresa', 16.00, 'Pastel de calabresa'),
                ('Carne', 16.50, 'Pastel de carne'),
                ('Carne com queijo', 19.00, 'Carne com queijo'),
                ('Carne com ovo', 17.00, 'Carne com ovo'),
                ('Carne seca', 19.50, 'Pastel de carne seca'),
                ('Cinco queijos', 20.50, 'Cinco tipos de queijo'),
                ('Costela', 19.50, 'Pastel de costela'),
                ('Frango com catupiry', 19.00, 'Frango desfiado com catupiry'),
                ('Misto', 17.50, 'Presunto e queijo'),
                ('Palmito', 18.50, 'Pastel de palmito'),
                ('Pernil', 18.00, 'Pastel de pernil'),
                ('Pernil com queijo', 19.50, 'Pernil com queijo'),
                ('Pizza', 17.50, 'Mussarela, presunto, orégano e tomate'),
                ('Quatro queijos', 19.50, 'Quatro tipos de queijo'),
                ('Queijo', 16.50, 'Pastel de queijo'),
                ('Queijo c/ bacon', 18.50, 'Queijo com bacon'),
                ('Queijo fresco', 17.50, 'Pastel de queijo fresco'),
            ]
        },
        'Pastéis Doces': {
            'ordem': 2,
            'emoji': '🍬',
            'produtos': [
                ('Banana, açúcar e canela', 16.00, 'Banana com açúcar e canela'),
                ('Banana com nutella', 20.50, 'Banana com nutella'),
                ('Beijinho', 17.00, 'Pastel de beijinho'),
                ('Brigadeiro', 17.00, 'Pastel de brigadeiro'),
                ('Chocolate', 16.50, 'Pastel de chocolate'),
                ('Chocolate com nozes', 18.50, 'Chocolate com nozes'),
                ('Doce de leite', 17.00, 'Pastel de doce de leite'),
                ('Doce de leite com coco', 17.50, 'Doce de leite com coco'),
                ('Damasco com geleia de morango', 19.50, 'Damasco com geleia de morango'),
                ('Mineiro', 17.50, 'Queijo fresco com doce de leite'),
                ('Nutella', 21.50, 'Pastel de nutella'),
                ('Nutela com morango', 22.50, 'Nutella com morango'),
                ('Romeu e Julieta', 17.00, 'Queijo fresco com goiabada'),
                ('Prestígio', 18.50, 'Chocolate com coco'),
                ('KitKat', 19.50, 'Pastel de KitKat'),
            ]
        },
        'Pastel Assado': {
            'ordem': 3,
            'emoji': '🔥',
            'produtos': [
                ('Pasteloni Brigadeiro', 7.00, 'Massa frita polvilhada com açúcar - Brigadeiro'),
                ('Pasteloni Creme', 7.00, 'Massa frita polvilhada com açúcar - Creme'),
                ('Pasteloni Chocolate', 7.00, 'Massa frita polvilhada com açúcar - Chocolate'),
                ('Pasteloni Doce de leite', 7.00, 'Massa frita polvilhada com açúcar - Doce de leite'),
                ('Pasteloni Doce de leite com coco', 7.00, 'Massa frita polvilhada com açúcar - Doce de leite com coco'),
                ('Pasteloni Leite Ninho', 7.00, 'Massa frita polvilhada com açúcar - Leite Ninho'),
                ('Pasteloni Prestígio', 7.00, 'Massa frita polvilhada com açúcar - Prestígio'),
            ]
        },
        'Mini Pastéis (06 unid.)': {
            'ordem': 4,
            'emoji': '🧁',
            'produtos': [
                ('Mini Bacalhau', 40.80, 'Porção com 06 unidades'),
                ('Mini Brócolis com queijo e bacon', 37.80, 'Porção com 06 unidades'),
                ('Mini Calabresa', 36.80, 'Porção com 06 unidades'),
                ('Mini Calabresa com catupiry', 37.80, 'Porção com 06 unidades'),
                ('Mini Carne', 36.80, 'Porção com 06 unidades'),
                ('Mini Carne seca', 39.80, 'Porção com 06 unidades'),
                ('Mini Carne seca com catupiry', 40.80, 'Porção com 06 unidades'),
                ('Mini Carne com queijo', 37.80, 'Porção com 06 unidades'),
                ('Mini Catupiry', 37.80, 'Porção com 06 unidades'),
                ('Mini Costela', 40.80, 'Porção com 06 unidades'),
                ('Mini Costela com barbecue', 40.80, 'Porção com 06 unidades'),
                ('Mini Frango com catupiry', 37.80, 'Porção com 06 unidades'),
                ('Mini Frango, cheddar e bacon', 38.80, 'Porção com 06 unidades'),
                ('Mini Mista 2 sabores', 40.80, 'Porção com 06 unidades'),
                ('Mini Palmito', 37.80, 'Porção com 06 unidades'),
                ('Mini Pernil', 36.80, 'Porção com 06 unidades'),
                ('Mini Pernil com barbecue', 36.80, 'Porção com 06 unidades'),
                ('Mini Pepperoni, queijo e tomate', 39.80, 'Porção com 06 unidades'),
                ('Mini Quatro queijos', 39.80, 'Porção com 06 unidades'),
                ('Mini Queijo', 36.80, 'Porção com 06 unidades'),
                ('Mini Queijo com bacon', 37.80, 'Porção com 06 unidades'),
                ('Mini Queijo com tomate', 37.80, 'Porção com 06 unidades'),
                ('Adicional de queijo', 2.00, 'Adicional de queijo'),
            ]
        },
        'Mini Pastéis Doces (06 unid.)': {
            'ordem': 5,
            'emoji': '🍫',
            'produtos': [
                ('Mini Beijinho', 36.80, 'Porção com 06 unidades'),
                ('Mini Catupiry com doce de leite', 40.80, 'Porção com 06 unidades'),
                ('Mini Catupiry com goiabada', 40.80, 'Porção com 06 unidades'),
                ('Mini Chocolate', 36.80, 'Porção com 06 unidades'),
                ('Mini Chocolate com nozes', 39.80, 'Porção com 06 unidades'),
                ('Mini Doce de leite', 36.80, 'Porção com 06 unidades'),
                ('Mini Doce de leite com coco', 37.80, 'Porção com 06 unidades'),
                ('Mini Doce de leite com nozes', 39.80, 'Porção com 06 unidades'),
                ('Mini Nutella', 39.80, 'Porção com 06 unidades'),
                ('Mini Nutella com morango', 40.80, 'Porção com 06 unidades'),
                ('Mini Queijo com goiabada', 37.80, 'Porção com 06 unidades'),
                ('Mini Mista 2 sabores (doce)', 40.80, 'Porção com 06 unidades'),
                ('Mini KitKat', 39.80, 'Porção com 06 unidades'),
            ]
        },
        'Pastéis Aperitivo (24 unid.)': {
            'ordem': 6,
            'emoji': '🎉',
            'produtos': [
                ('Aperitivo Bacalhau', 39.80, 'Porção com 24 unidades'),
                ('Aperitivo Carne', 35.80, 'Porção com 24 unidades'),
                ('Aperitivo Catupiry', 38.80, 'Porção com 24 unidades'),
                ('Aperitivo Costela', 38.80, 'Porção com 24 unidades'),
                ('Aperitivo Carne seca', 38.80, 'Porção com 24 unidades'),
                ('Aperitivo Mista 2 sabores', 39.80, 'Porção com 24 unidades'),
                ('Aperitivo Queijo', 35.80, 'Porção com 24 unidades'),
                ('Aperitivo Vento', 31.80, 'Porção com 24 unidades'),
            ]
        },
        'Porções': {
            'ordem': 7,
            'emoji': '🍟',
            'produtos': [
                ('Batata frita (individual)', 10.80, 'Porção individual'),
                ('Batata frita (2 pessoas)', 22.80, 'Porção para 2 pessoas'),
                ('Batata frita (família)', 32.80, 'Porção família'),
                ('Batata frita cheddar e bacon (ind.)', 15.80, 'Porção individual'),
                ('Batata frita cheddar e bacon (2p)', 26.80, 'Porção para 2 pessoas'),
                ('Batata frita cheddar e bacon (fam.)', 39.80, 'Porção família'),
                ('Batata frita catupiry e bacon (ind.)', 15.80, 'Porção individual'),
                ('Batata frita catupiry e bacon (2p)', 26.80, 'Porção para 2 pessoas'),
                ('Batata frita catupiry e bacon (fam.)', 39.80, 'Porção família'),
                ('Salgados Fritos e Assados', 10.50, 'Porção de salgados variados'),
            ]
        },
        'Bebidas': {
            'ordem': 8,
            'emoji': '🥤',
            'produtos': [
                ('Coca-Cola / Fanta / Sprite 290ml', 7.50, 'Refrigerante lata 290ml'),
                ('Coca-Cola / Fanta / Sprite 350ml', 8.00, 'Refrigerante lata 350ml'),
                ('Coca-Cola / Fanta / Sprite 600ml', 9.50, 'Refrigerante 600ml'),
                ('Itubaina Retro 355ml', 6.50, 'Guaraná Itubaina Retrô'),
                ('H2OH Limoneto 500ml', 9.00, 'Água saborizada'),
                ('H2OH Limão 500ml', 9.00, 'Água saborizada limão'),
                ('Schweppes Citrus 350ml', 8.00, 'Schweppes Citrus'),
                ('Tônica Antarctica 350ml', 8.00, 'Água tônica'),
                ('Água sem gás', 4.50, 'Garrafa de água'),
                ('Água com gás', 5.50, 'Garrafa de água com gás'),
                ('Energético Red Bull', 13.00, 'Red Bull'),
                ('Copo com limão e gelo', 1.00, 'Copo com limão e gelo'),
            ]
        },
        'Bebidas Quentes': {
            'ordem': 9,
            'emoji': '☕',
            'produtos': [
                ('Expresso illy', 7.50, 'Café expresso illy'),
                ('Expresso curto', 7.50, 'Café expresso curto'),
                ('Cappuccino', 8.80, 'Cappuccino'),
                ('Café com leite', 8.80, 'Café com leite'),
                ('Chocolate quente', 8.80, 'Chocolate quente'),
                ('Adicional de chantily', 2.50, 'Adicional de chantily'),
            ]
        },
        'Soda Italiana': {
            'ordem': 10,
            'emoji': '🍹',
            'produtos': [
                ('Soda Maçã Verde', 17.80, 'Soda italiana de maçã verde'),
                ('Soda Grenadine', 17.80, 'Frutas vermelhas'),
                ('Soda Morango', 17.80, 'Soda italiana de morango'),
                ('Soda Pêssego', 17.80, 'Soda italiana de pêssego'),
                ('Soda Limão Siciliano', 17.80, 'Soda italiana de limão siciliano'),
                ('Soda Gengibre', 17.80, 'Soda italiana de gengibre'),
                ('Soda Cranberry', 17.80, 'Soda italiana de cranberry'),
                ('Soda Kiwi', 17.80, 'Soda italiana de kiwi'),
                ('Soda Maracujá', 17.80, 'Soda italiana de maracujá'),
                ('Soda Melão', 17.80, 'Soda italiana de melão'),
                ('Soda Tangerina', 17.80, 'Soda italiana de tangerina'),
                ('Pink Lemonade', 18.80, 'Cranberry, morango ou grenadine'),
            ]
        },
        'Chás Gelados': {
            'ordem': 11,
            'emoji': '🍵',
            'produtos': [
                ('Chá Limão Siciliano', 15.80, 'Chá gelado de limão siciliano'),
                ('Chai (Indiano)', 15.80, 'Chá indiano gelado'),
            ]
        },
        'Milk-Shakes': {
            'ordem': 12,
            'emoji': '🥛',
            'produtos': [
                ('Milk Shake Café', 18.50, 'Milk shake de café'),
                ('Milk Shake Cappuccino', 18.50, 'Milk shake de cappuccino'),
                ('Milk Shake Chocolate', 18.50, 'Milk shake de chocolate'),
                ('Milk Shake Morango', 19.50, 'Milk shake de morango'),
                ('Milk Shake Ovomaltine', 19.50, 'Milk shake de ovomaltine'),
            ]
        },
        'Chopp': {
            'ordem': 13,
            'emoji': '🍺',
            'produtos': [
                ('Chopp Claro 350ml', 12.80, 'Chopp claro'),
                ('Chopp de Vinho', 14.90, 'Chopp de vinho'),
                ('Chopp com Groselha', 13.80, 'Chopp com groselha'),
                ('Chopp com Menta', 15.80, 'Chopp com menta'),
            ]
        },
        'Doses (Vodka)': {
            'ordem': 14,
            'emoji': '🍸',
            'produtos': [
                ('Dose de Absolut', 18.00, 'Dose de vodka Absolut'),
                ('Dose de Vodka', 10.00, 'Dose de vodka nacional'),
            ]
        },
        'Doses (Whisky)': {
            'ordem': 15,
            'emoji': '🥃',
            'produtos': [
                ("Jack Daniel's", 20.00, "Dose de Jack Daniel's"),
                ('Black Label', 22.00, 'Dose de Johnnie Walker Black Label'),
                ('Red Label', 18.00, 'Dose de Johnnie Walker Red Label'),
                ("Jameson's", 20.00, "Dose de Jameson's"),
            ]
        },
        "Drink's": {
            'ordem': 16,
            'emoji': '🍸',
            'produtos': [
                ('Soda Italiana com vodka', 20.00, 'Soda italiana com vodka Smirnoff Ice 275ml'),
            ]
        },
        'Caipirinha (Cachaça)': {
            'ordem': 17,
            'emoji': '🍋',
            'produtos': [
                ('Caipirinha de Limão', 17.80, 'Caipirinha de limão'),
                ('Caipirinha de Abacaxi', 19.80, 'Caipirinha de abacaxi'),
                ('Caipirinha de Morango', 19.80, 'Caipirinha de morango'),
                ('Caipirinha de Kiwi', 19.80, 'Caipirinha de kiwi'),
                ('Caipirinha Tropical', 19.80, 'Morango e kiwi'),
            ]
        },
        'Caipiroska (Vodka)': {
            'ordem': 18,
            'emoji': '🍋‍🟩',
            'produtos': [
                ('Caipiroska de Limão', 19.80, 'Caipiroska de limão'),
                ('Caipiroska de Abacaxi', 20.80, 'Caipiroska de abacaxi'),
                ('Caipiroska de Morango', 21.80, 'Caipiroska de morango'),
                ('Caipiroska de Kiwi', 21.80, 'Caipiroska de kiwi'),
                ('Caipiroska Tropical', 22.80, 'Morango e kiwi'),
            ]
        },
        'Caipisaquê (Saquê)': {
            'ordem': 19,
            'emoji': '🍶',
            'produtos': [
                ('Caipisaquê de Limão', 19.80, 'Caipisaquê de limão'),
                ('Caipisaquê de Abacaxi', 20.80, 'Caipisaquê de abacaxi'),
                ('Caipisaquê de Morango', 21.80, 'Caipisaquê de morango'),
                ('Caipisaquê de Kiwi', 21.80, 'Caipisaquê de kiwi'),
                ('Caipisaquê Tropical', 22.80, 'Morango e kiwi'),
            ]
        },
        'Sucos Naturais': {
            'ordem': 20,
            'emoji': '🧃',
            'produtos': [
                ('Suco de Abacaxi', 16.50, 'Água, leite, laranja ou água de coco'),
                ('Suco de Açaí', 20.50, 'Água, leite, laranja ou água de coco'),
                ('Suco de Acerola', 16.00, 'Água, leite, laranja ou água de coco'),
                ('Suco de Amora', 16.00, 'Água, leite, laranja ou água de coco'),
                ('Suco de Caju', 16.00, 'Água, leite, laranja ou água de coco'),
                ('Suco de Coco', 17.00, 'Água, leite ou laranja'),
                ('Suco de Frutas Vermelhas', 16.50, 'Água, leite, laranja ou água de coco'),
                ('Suco de Goiaba', 16.50, 'Água, leite, laranja ou água de coco'),
                ('Suco de Laranja', 16.00, 'Natural'),
                ('Suco de Limão', 15.50, 'Água, leite, laranja ou água de coco'),
                ('Suco de Mamão', 16.50, 'Água, leite, laranja ou água de coco'),
                ('Suco de Manga', 16.00, 'Água, leite, laranja ou água de coco'),
                ('Suco de Maracujá', 16.00, 'Água, leite, laranja ou água de coco'),
                ('Suco de Melão', 16.50, 'Água, leite, laranja ou água de coco'),
                ('Suco de Morango', 16.50, 'Água, leite, laranja ou água de coco'),
                ('Suco de Pêssego', 16.50, 'Água, leite, laranja ou água de coco'),
                ('Suco de Uva', 15.50, 'Água, leite, laranja ou água de coco'),
            ]
        },
        'Sucos Especiais': {
            'ordem': 21,
            'emoji': '🥝',
            'produtos': [
                ('Abacaxi com gengibre e laranja', 17.50, ''),
                ('Abacaxi com gengibre e limão', 17.00, ''),
                ('Abacaxi com hortelã e gengibre', 18.50, ''),
                ('Abacaxi com hortelã', 17.00, ''),
                ('Abacaxi com limão', 17.00, ''),
                ('Abacaxi com morango', 17.50, ''),
                ('Abacaxi com couve e hortelã', 17.50, ''),
                ('Abacaxi com hortelã e pêssego', 18.00, ''),
                ('Abacaxi com maçã e limão', 17.00, ''),
                ('Acerola com caju e laranja', 17.50, ''),
                ('Acerola com morango e laranja', 17.50, ''),
                ('Caju com abacaxi e gengibre', 17.00, ''),
                ('Cítrico: abacaxi com limão e laranja', 17.00, ''),
                ('Couve com hortelã e laranja', 17.00, ''),
                ('Couve com hortelã e limão', 17.00, ''),
                ('Goiaba com limão', 17.00, ''),
                ('Goiaba com hortelã', 17.50, ''),
                ('Laranja cremosa', 17.00, ''),
                ('Limão com hortelã', 15.50, ''),
                ('Limão cremoso', 17.00, ''),
                ('Limão suíço', 17.50, ''),
                ('Manga com morango e laranja', 18.00, ''),
                ('Melão com limão', 17.00, ''),
                ('Melão com framboesa e hortelã', 18.50, ''),
                ('Melão com hortelã e pêssego', 18.00, ''),
                ('Melão com hortelã', 17.50, ''),
                ('Melão com morango', 17.50, ''),
                ('Melão com pêssego', 17.50, ''),
                ('Melão com pêssego e limão', 18.00, ''),
                ('Morango com hortelã', 17.50, ''),
                ('Morango com limão', 17.50, ''),
                ('Uva com limão', 17.00, ''),
            ]
        },
        'Sucos Essenciais': {
            'ordem': 22,
            'emoji': '💚',
            'produtos': [
                ('Anti-Stress', 21.50, 'Açaí, maracujá e água de coco'),
                ('Anti-Gripal', 16.00, 'Laranja, acerola, gengibre, hortelã e mel'),
                ('Anti-Oxidante', 18.00, 'Uva e água de coco'),
                ('Detox', 17.00, 'Abacaxi, couve, gengibre e limão'),
                ('Sono Tranquilo', 15.50, 'Maracujá e camomila'),
            ]
        },
        'Vitaminas': {
            'ordem': 23,
            'emoji': '🍌',
            'produtos': [
                ('Vitamina Banana, maçã e mamão (leite)', 17.00, 'Leite ou laranja'),
                ('Vitamina Banana, maçã e morango (leite)', 17.50, 'Leite ou laranja'),
                ('Vitamina Banana, mamão e morango (leite)', 17.50, 'Leite ou laranja'),
            ]
        },
        'Açaí': {
            'ordem': 24,
            'emoji': '🟣',
            'produtos': [
                ('Monte seu Açaí', 22.80, 'Escolha até 2 ingredientes: Granola, Leite Ninho, Banana, Paçoca, Aveia, Nutella, Leite Condensado, Morango, Maçã, Mel, Ovomaltine, Abacaxi'),
                ('Açaí com banana', 21.00, 'Açaí com banana'),
                ('Açaí com banana, mamão e morango', 21.50, 'Açaí completo'),
                ('Açaí com mamão', 21.00, 'Açaí com mamão'),
                ('Açaí com morango', 21.50, 'Açaí com morango'),
                ('Ingrediente extra', 2.00, 'Adicional por ingrediente extra'),
            ]
        },
        'Açaí Trifásico': {
            'ordem': 25,
            'emoji': '🍨',
            'produtos': [
                ('Açaí Trifásico', 22.50, 'Açaí, leite, leite condensado em pó'),
                ('Açaí Ninho', 25.00, 'Açaí, Leite Ninho e leite condensado'),
                ('Açaí Turbo', 21.00, 'Açaí com amendoim'),
            ]
        },
        'Frappê': {
            'ordem': 26,
            'emoji': '🧊',
            'produtos': [
                ('Frappê Abacaxi com coco', 18.50, ''),
                ('Frappê Achocolatado', 17.00, ''),
                ('Frappê Chocotily', 18.00, ''),
                ('Frappê Coco com morango', 18.00, ''),
                ('Frappê Coco em dobro', 18.50, ''),
                ('Frappê Duo', 18.00, '1/2 Morango e 1/2 Maracujá'),
                ('Frappê Frutas vermelhas', 18.50, ''),
                ('Frappê Maracujá com morango', 18.00, ''),
                ('Frappê Maracujá', 17.00, ''),
                ('Frappê Morango', 18.00, ''),
                ('Frappê Pêssego com morango', 18.00, ''),
                ('Frappê Uva com morango', 18.00, ''),
                ('Frappê Uva em dobro', 18.00, ''),
            ]
        },
    }

    for cat_nome, cat_data in cardapio.items():
        cat = Categoria(nome=cat_nome, ordem=cat_data['ordem'])
        db.session.add(cat)
        db.session.flush()

        for prod_nome, preco, descricao in cat_data['produtos']:
            prod = Produto(
                nome=prod_nome,
                preco=preco,
                descricao=descricao,
                categoria_id=cat.id,
                imagem=cat_data.get('emoji', '🍽️')
            )
            db.session.add(prod)

    db.session.commit()

    # Create sample tables (1-20)
    for i in range(1, 21):
        token = secrets.token_urlsafe(16)
        mesa = Mesa(numero=i, token=token)
        db.session.add(mesa)
    db.session.commit()

    print("✅ Banco de dados populado com sucesso!")

# ─── Main ─────────────────────────────────────────────────────
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        seed_database()
    print("\n🏪 Pastelier — Sistema de Gestão iniciado!")
    print("📋 Acesse: http://localhost:5000")
    print("👤 Login admin: admin / admin123")
    print("👨‍🍳 Login cozinha: cozinha / cozinha123")
    print("🧑‍🍳 Login garçom: garcom / garcom123")
    print("💰 Login caixa: caixa / caixa123\n")
    socketio.run(app, host='0.0.0.0', port=5000, debug=True, allow_unsafe_werkzeug=True)
