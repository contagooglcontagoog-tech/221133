import base64
import os
import re
from dotenv import load_dotenv
from flask import Flask, render_template, jsonify, request, Response
from brazilfiscalreport.danfe import Danfe
from eship_api import EShipAPI

load_dotenv()

app = Flask(__name__)
api = EShipAPI(os.environ.get("ESHIP_API_KEY", ""))

STATUS_OPCOES = [
    {"id": 1, "descricao": "Lançado"},
    {"id": 2, "descricao": "Emitido"},
    {"id": 3, "descricao": "Em operação"},
    {"id": 4, "descricao": "Conferida"},
    {"id": 5, "descricao": "Aguardando documentação"},
    {"id": 6, "descricao": "Aguardando Expedição"},
    {"id": 7, "descricao": "Em Expedição"},
    {"id": 8, "descricao": "Concluida/Despachada"},
    {"id": 9, "descricao": "Aguardando reenvio"},
    {"id": 10, "descricao": "Cancelada"},
    {"id": 11, "descricao": "Devolvida"},
]

PERIODO_OPCOES = [
    {"id": 10004, "descricao": "Hoje"},
    {"id": 10005, "descricao": "Ontem"},
    {"id": 10003, "descricao": "Mês Atual"},
    {"id": 10001, "descricao": "Mês Anterior"},
    {"id": 10006, "descricao": "Mês Retrasado"},
]


def _fmt_documento(cnpj, cpf):
    if cnpj:
        cnpj = cnpj.strip()
        if len(cnpj) == 14:
            return f"{cnpj[0:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:14]}"
        return cnpj
    if cpf:
        cpf = cpf.strip()
        if len(cpf) == 11:
            return f"{cpf[0:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:11]}"
        return cpf
    return ""


def _fmt_endereco(end):
    if not isinstance(end, dict):
        return {}
    municipio = end.get("municipio") or {}
    estado = municipio.get("estado") or {}
    return {
        "logradouro": end.get("logradouro", ""),
        "numero": end.get("numero", ""),
        "complemento": end.get("complemento", ""),
        "bairro": end.get("bairro", ""),
        "cidade": municipio.get("descricao", ""),
        "uf": estado.get("sigla", ""),
        "cep": end.get("codigoPostal", ""),
        "telefone": end.get("telefone", ""),
        "celular": end.get("celular", ""),
        "completo": ", ".join(filter(None, [
            f"{end.get('logradouro','')}, {end.get('numero','')}".strip(", "),
            end.get("complemento", ""),
            end.get("bairro", ""),
            f"{municipio.get('descricao','')}/{estado.get('sigla','')}".strip("/"),
            f"CEP {end.get('codigoPostal','')}" if end.get("codigoPostal") else "",
        ]))
    }


def _fmt_valor(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return 0.0


def formatar_pedido(o):
    infos = o.get("infos") or {}

    status_obj = o.get("status") or {}
    tipo_obj = o.get("tipo") or {}
    destinatario = o.get("destinatario") or {}
    remetente = o.get("remetente") or {}
    end_dest = _fmt_endereco(o.get("enderecoDestinatario") or {})
    end_rem = _fmt_endereco(o.get("enderecoRemetente") or {})
    transporte = o.get("transporteSuperior") or {}
    armazem = o.get("armazem") or {}

    telefone = end_dest.get("celular") or end_dest.get("telefone") or ""

    chave_nf = infos.get("chave", "")
    nota_numero = infos.get("ndanotavenda", "")
    nota_xml_url = f"/api/pedido/{o.get('id')}/nota-xml" if nota_numero else ""
    nota_pdf_url = f"/api/pedido/{o.get('id')}/nota-pdf" if nota_numero else ""

    produtos = []
    qtd_itens = 0
    for p in (o.get("produtosOrdem") or []):
        prod = p.get("produto") or {}
        qtd = p.get("quantidade", 0) or 0
        qtd_itens += qtd
        produtos.append({
            "codigo": prod.get("codigo", ""),
            "descricao": prod.get("descricao", ""),
            "quantidade": qtd,
            "codigoBarras": prod.get("codigoBarras", ""),
        })

    return {
        "pedido": o.get("id"),
        "numero_origem": infos.get("norigem") or infos.get("identificadorexterno") or "",
        "data_lancamento": (o.get("dataHora") or {}).get("date", "")[:16],
        "tipo_ordem": tipo_obj.get("descricao", ""),
        "armazem": armazem.get("descricao", ""),

        "status": status_obj.get("descricao", ""),
        "status_cor": (status_obj.get("cor") or {}).get("hexadecimal", "#94a3b8"),

        "cliente_nome": destinatario.get("nome", "N/A"),
        "cliente_documento": _fmt_documento(destinatario.get("cnpj", ""), destinatario.get("cpf", "")),
        "telefone": telefone if telefone else "Sem contato",
        "endereco": end_dest,

        "remetente_nome": remetente.get("nome", ""),
        "endereco_remetente": end_rem,

        "transportadora": transporte.get("nome", "N/A"),

        "nota_numero": nota_numero,
        "nota_serie": infos.get("seriedanota", ""),
        "nota_chave": chave_nf,
        "nota_data_emissao": infos.get("datadeemissaodanota", ""),
        "nota_valor": _fmt_valor(infos.get("valornota")),
        "valor_frete": _fmt_valor(infos.get("valorfrete")),
        "nota_xml_url": nota_xml_url,
        "nota_pdf_url": nota_pdf_url,

        "quantidade_itens": qtd_itens,
        "produtos": produtos,

        "observacao": o.get("observacao", ""),
    }


def _extrair_dados(res):
    """Normaliza a resposta bruta da eShip v3 pra lista de ordens + paginação."""
    if not isinstance(res, dict):
        return None, {"erro": "Resposta inesperada da API da eShip"}
    if res.get("erro"):
        return None, {"erro": res.get("msg", "Falha ao consultar a API da eShip")}

    # A eShip retorna erros de validação (ex: api key faltando/inválida) em "erros",
    # com status HTTP 200 mesmo assim — sem checar isso, a tela só mostra "vazio".
    erros_eship = res.get("erros")
    if erros_eship:
        primeiro = erros_eship[0] if isinstance(erros_eship, list) else erros_eship
        msg = primeiro
        if isinstance(primeiro, dict):
            msg = (primeiro.get("erro") or {}).get("mensagem") or primeiro
        return None, {"erro": f"eShip: {msg}"}

    corpo = res.get("corpo") or {}
    body = corpo.get("body") or {}
    dados = body.get("dados", [])
    paginacao = body.get("dadosPaginacao", {})
    return dados, paginacao


@app.route('/')
def index():
    return render_template('index.html', status_opcoes=STATUS_OPCOES, periodo_opcoes=PERIODO_OPCOES)


@app.route('/api/pedidos')
def get_pedidos():
    periodo = request.args.get('periodo', '10004')
    status = request.args.get('status', '')
    busca = request.args.get('busca', '').strip()
    pagina = request.args.get('pagina', '1')
    quantidade = request.args.get('quantidade', '50')

    payload = {
        "pagina": int(pagina),
        "quantidadeRegistros": int(quantidade),
        "ordenacao": 2,  # Mais Recente
    }
    if busca:
        # Busca por número da ordem — ignora o filtro de período pra não esconder pedidos antigos
        payload["ordem"] = busca
    else:
        payload["periodoLancamento"] = int(periodo)
    if status:
        payload["statusOrdem"] = int(status)

    res = api.consultar_ordens(payload)
    dados, paginacao = _extrair_dados(res)

    if dados is None:
        return jsonify({"erro": paginacao.get("erro", "Falha ao consultar a API da eShip")}), 502

    pedidos = [formatar_pedido(o) for o in dados]

    return jsonify({
        "pedidos": pedidos,
        "paginacao": paginacao,
    })


@app.route('/api/pedido/<id_ordem>')
def get_pedido_detalhe(id_ordem):
    res = api.consultar_ordem_unica(id_ordem)
    dados, paginacao = _extrair_dados(res)

    if dados is None:
        return jsonify({"erro": paginacao.get("erro", "Falha ao consultar a API da eShip")}), 502
    if not dados:
        return jsonify({"erro": "Pedido não encontrado"}), 404

    pedido = formatar_pedido(dados[0])

    # O telefone do cliente frequentemente só existe dentro do XML da nota (<dest><fone>),
    # não nos campos de endereço que a eShip expõe na ordem. Busca como fallback.
    if pedido["telefone"] == "Sem contato" and pedido["nota_numero"]:
        xml_str, _, erro = _obter_xml_nota(id_ordem)
        if not erro and xml_str:
            fone_bruto = _extrair_fone_dest_xml(xml_str)
            if fone_bruto:
                pedido["telefone"] = _fmt_telefone(fone_bruto)
                pedido["telefone_origem"] = "nota_fiscal"

    return jsonify(pedido)


def _fmt_telefone(numero):
    """Formata uma sequência de dígitos de telefone BR pro padrão (XX) XXXXX-XXXX."""
    digitos = re.sub(r"\D", "", numero or "")
    if len(digitos) == 11:
        return f"({digitos[0:2]}) {digitos[2:7]}-{digitos[7:11]}"
    if len(digitos) == 10:
        return f"({digitos[0:2]}) {digitos[2:6]}-{digitos[6:10]}"
    return numero


def _extrair_fone_dest_xml(xml_str):
    """O telefone real do cliente só existe dentro do XML da nota (<dest><fone>),
    a eShip não replica esse dado nos campos da ordem (enderecoDestinatario)."""
    m_dest = re.search(r"<dest>.*?</dest>", xml_str, re.S)
    if not m_dest:
        return ""
    m_fone = re.search(r"<fone>([^<]*)</fone>", m_dest.group(0))
    return m_fone.group(1) if m_fone else ""


def _obter_xml_nota(id_ordem):
    """Busca e decodifica o XML da NFe (anexo xmldanfe) de uma ordem. Retorna (xml_str, numero_origem, erro)."""
    res = api.consultar_anexos_ordem({"ordem": str(id_ordem)})

    if not isinstance(res, dict) or res.get("erro"):
        return None, None, ("Falha ao consultar anexos na eShip", 502)

    dados = (res.get("corpo") or {}).get("body", {}).get("dados", [])
    if not dados:
        return None, None, ("Nenhum anexo encontrado para esse pedido", 404)

    anexos = dados[0].get("anexos") or {}
    xml_b64_list = anexos.get("xmldanfe")
    if not xml_b64_list:
        return None, None, ("Essa ordem ainda não tem XML de nota fiscal disponível", 404)

    try:
        xml_bytes = base64.b64decode(xml_b64_list[0])
    except Exception:
        return None, None, ("Falha ao decodificar o XML da nota", 500)

    numero_origem = dados[0].get("numeroOrigem") or id_ordem
    return xml_bytes.decode("utf-8"), numero_origem, None


@app.route('/api/pedido/<id_ordem>/nota-xml')
def get_nota_xml(id_ordem):
    """Baixa o XML oficial da NFe direto da eShip (anexo xmldanfe da ordem)."""
    xml_str, numero_origem, erro = _obter_xml_nota(id_ordem)
    if erro:
        msg, codigo = erro
        return jsonify({"erro": msg}), codigo

    return Response(
        xml_str.encode("utf-8"),
        mimetype="application/xml",
        headers={"Content-Disposition": f'attachment; filename="NFe_{numero_origem}_{id_ordem}.xml"'}
    )


@app.route('/api/pedido/<id_ordem>/nota-pdf')
def get_nota_pdf(id_ordem):
    """Gera o PDF do DANFE (documento auxiliar da nota fiscal) a partir do XML oficial."""
    xml_str, numero_origem, erro = _obter_xml_nota(id_ordem)
    if erro:
        msg, codigo = erro
        return jsonify({"erro": msg}), codigo

    try:
        danfe = Danfe(xml=xml_str)
        pdf_bytes = danfe.output()
    except Exception as e:
        return jsonify({"erro": f"Falha ao gerar o PDF da nota: {e}"}), 500

    return Response(
        bytes(pdf_bytes),
        mimetype="application/pdf",
        headers={"Content-Disposition": f'inline; filename="DANFE_{numero_origem}_{id_ordem}.pdf"'}
    )


if __name__ == '__main__':
    app.run(debug=True, port=5000, host="0.0.0.0")
