import base64
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.contrib.auth import authenticate
from django.contrib.auth.decorators import login_required
from django.db import connection, transaction
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt

from .models import Item


MAX_ITENS_LOTE = 500
MAX_VALOR_UNITARIO = Decimal('99999999.99')


def _json_response(payload, status=200, headers=None):
    response = JsonResponse(
        payload,
        status=status,
        json_dumps_params={'ensure_ascii': False},
    )
    if headers:
        for chave, valor in headers.items():
            response[chave] = valor
    return response


def _erro_autenticacao(mensagem='Autenticação necessária.'):
    return _json_response(
        {'erro': mensagem},
        status=401,
        headers={'WWW-Authenticate': 'Basic realm="Super Estoque API"'},
    )


def _autenticar_api(request, validar_csrf_sessao=False):
    """Autentica via HTTP Basic Auth (clientes externos) ou sessão Django (navegador)."""
    auth_header = request.META.get('HTTP_AUTHORIZATION', '')

    if auth_header:
        partes = auth_header.split(' ', 1)
        if len(partes) != 2 or partes[0].lower() != 'basic':
            return None, _erro_autenticacao(
                'Cabeçalho Authorization inválido. Use HTTP Basic Auth.'
            )

        try:
            credenciais = base64.b64decode(partes[1].strip()).decode('utf-8')
            username, password = credenciais.split(':', 1)
        except Exception:
            return None, _erro_autenticacao(
                'Credenciais Basic Auth malformadas.'
            )

        user = authenticate(request, username=username, password=password)
        if user is None or not user.is_active:
            return None, _erro_autenticacao('Usuário ou senha inválidos.')

        return user, None

    if request.user.is_authenticated:
        if validar_csrf_sessao:
            csrf_erro = CsrfViewMiddleware(lambda r: None).process_view(
                request, None, (), {}
            )
            if csrf_erro is not None:
                return None, _json_response(
                    {'erro': 'Token CSRF ausente ou inválido.'},
                    status=403,
                )
        return request.user, None

    return None, _erro_autenticacao(
        'Envie credenciais via HTTP Basic Auth ou esteja autenticado na sessão.'
    )


def _serializar_item(item):
    return {
        'id': item.id,
        'codigo': item.codigo,
        'nome': item.nome,
        'quantidade': item.quantidade,
        'valor_unitario': float(item.valor_unitario),
        'valor_total': float(item.valor_total),
        'etiqueta_url': f'/etiqueta/{item.id}/',
        'qrcode_url': f'/etiqueta/{item.id}/qrcode/',
    }


def _validar_item_lote(registro):
    if not isinstance(registro, dict):
        return None, 'Cada item do lote deve ser um objeto JSON.'

    erros = []

    codigo_raw = registro.get('codigo')
    if codigo_raw is None or not str(codigo_raw).strip():
        erros.append('Campo "codigo" é obrigatório.')
        codigo = ''
    else:
        codigo = str(codigo_raw).strip()
        if len(codigo) > 50:
            erros.append('Campo "codigo" deve ter no máximo 50 caracteres.')

    nome_raw = registro.get('nome')
    if nome_raw is None or not str(nome_raw).strip():
        erros.append('Campo "nome" é obrigatório.')
        nome = ''
    else:
        nome = str(nome_raw).strip()
        if len(nome) > 100:
            erros.append('Campo "nome" deve ter no máximo 100 caracteres.')

    qtd_raw = registro.get('quantidade')
    quantidade = None
    if isinstance(qtd_raw, bool) or qtd_raw is None or qtd_raw == '':
        erros.append('Campo "quantidade" deve ser um número inteiro >= 0.')
    else:
        try:
            if isinstance(qtd_raw, float) and not qtd_raw.is_integer():
                raise ValueError('Não inteiro')
            quantidade = int(qtd_raw)
            if quantidade < 0:
                erros.append('Campo "quantidade" não pode ser negativo.')
        except (ValueError, TypeError):
            erros.append('Campo "quantidade" deve ser um número inteiro >= 0.')

    valor_raw = registro.get('valor_unitario')
    valor_unitario = None
    if isinstance(valor_raw, bool) or valor_raw is None or str(valor_raw).strip() == '':
        erros.append('Campo "valor_unitario" deve ser um número >= 0.')
    else:
        try:
            texto_valor = str(valor_raw).strip().replace('R$', '').strip()
            if ',' in texto_valor and '.' in texto_valor:
                texto_valor = texto_valor.replace('.', '').replace(',', '.')
            elif ',' in texto_valor:
                texto_valor = texto_valor.replace(',', '.')
            valor_unitario = Decimal(texto_valor).quantize(
                Decimal('0.01'),
                rounding=ROUND_HALF_UP,
            )
            if valor_unitario < 0:
                erros.append('Campo "valor_unitario" não pode ser negativo.')
            elif valor_unitario > MAX_VALOR_UNITARIO:
                erros.append('Campo "valor_unitario" excede o limite suportado.')
        except (InvalidOperation, ValueError):
            erros.append('Campo "valor_unitario" deve ser um número válido.')

    if erros:
        return None, ' '.join(erros)

    return {
        'codigo': codigo,
        'nome': nome,
        'quantidade': quantidade,
        'valor_unitario': valor_unitario,
    }, None


def _executar_lote(user, itens_validados, modo):
    criados = 0
    atualizados = 0
    processados = []

    for indice, dados in itens_validados:
        existente = (
            Item.objects
            .filter(usuario=user, codigo=dados['codigo'])
            .order_by('id')
            .first()
        )

        if existente is None:
            item = Item.objects.create(
                usuario=user,
                codigo=dados['codigo'],
                nome=dados['nome'],
                quantidade=dados['quantidade'],
                valor_unitario=dados['valor_unitario'],
            )
            criados += 1
            acao = 'criado'
        else:
            existente.nome = dados['nome']
            existente.valor_unitario = dados['valor_unitario']
            if modo == 'somar':
                existente.quantidade += dados['quantidade']
            else:
                existente.quantidade = dados['quantidade']
            existente.save()
            item = existente
            atualizados += 1
            acao = 'atualizado'

        processados.append({
            'indice': indice,
            'acao': acao,
            'item': _serializar_item(item),
        })

    return criados, atualizados, processados


def api_health(request):
    if request.method != 'GET':
        return _json_response({'erro': 'Método não permitido. Use GET.'}, status=405)

    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        banco_status = 'conectado'
        http_status = 200
        status_geral = 'ok'
    except Exception:
        banco_status = 'indisponivel'
        http_status = 503
        status_geral = 'degradado'

    return _json_response(
        {
            'status': status_geral,
            'servico': 'Super Estoque API',
            'versao': '1.0',
            'banco': banco_status,
        },
        status=http_status,
    )


def api_itens(request):
    if request.method != 'GET':
        return _json_response({'erro': 'Método não permitido. Use GET.'}, status=405)

    user, erro_resp = _autenticar_api(request)
    if erro_resp:
        return erro_resp

    itens = Item.objects.filter(usuario=user).order_by('id')

    q = (request.GET.get('q') or '').strip()
    codigo = (request.GET.get('codigo') or '').strip()

    if codigo:
        itens = itens.filter(codigo__iexact=codigo)
    elif q:
        itens = itens.filter(nome__icontains=q) | itens.filter(codigo__icontains=q)
        itens = itens.distinct().order_by('id')

    lista = [_serializar_item(i) for i in itens]
    total_unidades = sum(i['quantidade'] for i in lista)
    valor_total = round(sum(i['valor_total'] for i in lista), 2)

    return _json_response({
        'usuario': user.username,
        'total_produtos': len(lista),
        'total_unidades': total_unidades,
        'valor_total_estocado': valor_total,
        'itens': lista,
    })


def api_item_por_codigo(request, codigo):
    if request.method != 'GET':
        return _json_response({'erro': 'Método não permitido. Use GET.'}, status=405)

    user, erro_resp = _autenticar_api(request)
    if erro_resp:
        return erro_resp

    item = (
        Item.objects
        .filter(usuario=user, codigo=codigo)
        .order_by('id')
        .first()
    )

    if item is None:
        return _json_response(
            {'erro': f'Nenhum produto encontrado com o código "{codigo}".'},
            status=404,
        )

    return _json_response({'item': _serializar_item(item)})


@csrf_exempt
def api_itens_lote(request):
    if request.method != 'POST':
        return _json_response({'erro': 'Método não permitido. Use POST.'}, status=405)

    user, erro_resp = _autenticar_api(request, validar_csrf_sessao=True)
    if erro_resp:
        return erro_resp

    try:
        body = json.loads(request.body.decode('utf-8') or '{}')
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _json_response(
            {'erro': 'Corpo da requisição inválido. Envie um JSON válido.'},
            status=400,
        )

    if isinstance(body, list):
        lista_bruta = body
        modo = 'substituir'
        atomico = False
    elif isinstance(body, dict):
        lista_bruta = body.get('itens')
        modo = str(body.get('modo', 'substituir')).strip().lower()
        atomico = bool(body.get('atomico', False))
    else:
        return _json_response(
            {'erro': 'Estrutura JSON inválida. Envie {"itens": [...]} ou uma lista JSON.'},
            status=400,
        )

    if modo not in ('substituir', 'somar'):
        return _json_response(
            {'erro': 'Campo "modo" inválido. Valores aceitos: "substituir" ou "somar".'},
            status=400,
        )

    if not isinstance(lista_bruta, list) or len(lista_bruta) == 0:
        return _json_response(
            {'erro': 'Informe uma lista não vazia no campo "itens".'},
            status=400,
        )

    if len(lista_bruta) > MAX_ITENS_LOTE:
        return _json_response(
            {'erro': f'Limite excedido: máximo de {MAX_ITENS_LOTE} itens por lote.'},
            status=400,
        )

    itens_validados = []
    erros = []

    for indice, registro in enumerate(lista_bruta):
        dados, erro = _validar_item_lote(registro)
        if erro:
            erros.append({
                'indice': indice,
                'codigo': registro.get('codigo') if isinstance(registro, dict) else None,
                'erro': erro,
            })
        else:
            itens_validados.append((indice, dados))

    if atomico and erros:
        return _json_response(
            {
                'status': 'erro',
                'modo': modo,
                'atomico': True,
                'mensagem': 'Lote cancelado em modo atômico devido a erros de validação.',
                'resumo': {
                    'total_recebidos': len(lista_bruta),
                    'criados': 0,
                    'atualizados': 0,
                    'erros': len(erros),
                },
                'itens_processados': [],
                'erros': erros,
            },
            status=400,
        )

    if not itens_validados:
        return _json_response(
            {
                'status': 'erro',
                'modo': modo,
                'atomico': atomico,
                'resumo': {
                    'total_recebidos': len(lista_bruta),
                    'criados': 0,
                    'atualizados': 0,
                    'erros': len(erros),
                },
                'itens_processados': [],
                'erros': erros,
            },
            status=400,
        )

    with transaction.atomic():
        criados, atualizados, processados = _executar_lote(
            user,
            itens_validados,
            modo,
        )

    if erros:
        status_texto = 'parcial'
        http_status = 207
    elif criados > 0 and atualizados == 0:
        status_texto = 'sucesso'
        http_status = 201
    else:
        status_texto = 'sucesso'
        http_status = 200

    return _json_response(
        {
            'status': status_texto,
            'modo': modo,
            'atomico': atomico,
            'resumo': {
                'total_recebidos': len(lista_bruta),
                'criados': criados,
                'atualizados': atualizados,
                'erros': len(erros),
            },
            'itens_processados': processados,
            'erros': erros,
        },
        status=http_status,
    )


@login_required
def api_docs(request):
    return render(request, 'api_docs.html')
