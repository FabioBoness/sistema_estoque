from decimal import Decimal
from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont


QR_API_URL = "https://api.qrserver.com/v1/create-qr-code/"


class QRCodeAPIError(Exception):
    pass


def _formatar_brl(valor):
    return (
        f"R$ {valor:,.2f}"
        .replace(",", "X")
        .replace(".", ",")
        .replace("X", ".")
    )


def montar_conteudo_etiqueta(item):
    valor_unitario = Decimal(str(item.valor_unitario))
    valor_total = valor_unitario * item.quantidade

    return "\n".join([
        f"Produto: {item.nome}",
        f"Código: {item.codigo}",
        f"Quantidade: {item.quantidade}",
        f"Valor Unitário: {_formatar_brl(valor_unitario)}",
        f"Valor Total Estocado: {_formatar_brl(valor_total)}",
    ])


def gerar_qrcode_png(conteudo, tamanho="240x240", timeout=8):
    params = urlencode({
        "size": tamanho,
        "format": "png",
        "margin": 10,
        "charset-source": "UTF-8",
        "data": conteudo,
    })
    url = f"{QR_API_URL}?{params}"

    req = Request(
        url,
        headers={"User-Agent": "SuperEstoque-Django/1.0"}
    )

    try:
        with urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            content_type = resp.headers.get("Content-Type", "")
            dados = resp.read()
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise QRCodeAPIError(
            "Não foi possível conectar ao serviço externo de QR Code."
        ) from exc

    if status != 200 or "image" not in content_type or not dados:
        raise QRCodeAPIError(
            "O serviço externo retornou uma resposta inválida."
        )

    return dados


def _carregar_fonte(tamanho, negrito=False):
    candidatos = (
        ["arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf"]
        if negrito
        else ["arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"]
    )
    for fonte in candidatos:
        try:
            return ImageFont.truetype(fonte, tamanho)
        except OSError:
            continue
    return ImageFont.load_default(size=tamanho)


def _quebrar_texto(draw, texto, fonte, largura_max):
    palavras = texto.split()
    if not palavras:
        return [""]

    linhas = []
    linha_atual = ""

    for palavra in palavras:
        candidato = f"{linha_atual} {palavra}".strip()
        if draw.textlength(candidato, font=fonte) <= largura_max:
            linha_atual = candidato
        else:
            if linha_atual:
                linhas.append(linha_atual)
            # Se uma única palavra exceder a largura máxima, quebra por caractere
            if draw.textlength(palavra, font=fonte) <= largura_max:
                linha_atual = palavra
            else:
                parte = ""
                for ch in palavra:
                    if draw.textlength(parte + ch, font=fonte) <= largura_max:
                        parte += ch
                    else:
                        if parte:
                            linhas.append(parte)
                        parte = ch
                linha_atual = parte

    if linha_atual:
        linhas.append(linha_atual)

    return linhas


def montar_imagem_etiqueta_png(qrcode_png_bytes, nome, codigo):
    qr_img = Image.open(BytesIO(qrcode_png_bytes)).convert("RGB")
    qr_w, qr_h = qr_img.size

    padding_x = 36
    padding_y = 28
    largura = max(420, qr_w + padding_x * 2)
    largura_texto = largura - padding_x * 2

    fonte_nome = _carregar_fonte(24, negrito=True)
    fonte_codigo = _carregar_fonte(18, negrito=False)

    tmp_draw = ImageDraw.Draw(Image.new("RGB", (1, 1), "white"))
    linhas_nome = _quebrar_texto(tmp_draw, str(nome), fonte_nome, largura_texto)
    linhas_codigo = _quebrar_texto(
        tmp_draw,
        f"Código: {codigo}",
        fonte_codigo,
        largura_texto,
    )

    altura_linha_nome = 32
    altura_linha_codigo = 26
    bloco_nome_h = len(linhas_nome) * altura_linha_nome
    bloco_codigo_h = len(linhas_codigo) * altura_linha_codigo

    espaco_pos_nome = 18
    espaco_pos_qr = 18

    altura = (
        padding_y
        + bloco_nome_h
        + espaco_pos_nome
        + qr_h
        + espaco_pos_qr
        + bloco_codigo_h
        + padding_y
    )

    etiqueta = Image.new("RGB", (largura, altura), "white")
    draw = ImageDraw.Draw(etiqueta)

    # Borda discreta da etiqueta
    draw.rectangle(
        [(8, 8), (largura - 9, altura - 9)],
        outline="#cbd5e1",
        width=2,
    )

    y = padding_y
    for linha in linhas_nome:
        tw = draw.textlength(linha, font=fonte_nome)
        draw.text(
            ((largura - tw) / 2, y),
            linha,
            fill="#1e3a5f",
            font=fonte_nome,
        )
        y += altura_linha_nome

    y += espaco_pos_nome
    qr_x = (largura - qr_w) // 2
    etiqueta.paste(qr_img, (qr_x, y))
    y += qr_h + espaco_pos_qr

    for linha in linhas_codigo:
        tw = draw.textlength(linha, font=fonte_codigo)
        draw.text(
            ((largura - tw) / 2, y),
            linha,
            fill="#1f2937",
            font=fonte_codigo,
        )
        y += altura_linha_codigo

    buffer = BytesIO()
    etiqueta.save(buffer, format="PNG")
    return buffer.getvalue()
