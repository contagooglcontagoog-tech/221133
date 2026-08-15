import requests

class EShipAPI:
    def __init__(self, api_key):
        self.api_key = api_key
        self.base_url = "https://eladecora.eship.com.br/v3/"
        self.headers = {
            "api": self.api_key,
            "Content-Type": "application/json"
        }

    def _post(self, funcao, payload=None):
        """Faz o request blindado pra eShip usando a função correta"""
        url = f"{self.base_url}?api&funcao={funcao}"
        if payload is None: payload = {}

        try:
            res = requests.post(url, json=payload, headers=self.headers, timeout=30)
            if res.status_code == 200:
                try: return res.json()
                except: return {"erro": False, "raw": res.text}
            return {"erro": True, "codigo": res.status_code, "msg": res.text}
        except Exception as e:
            return {"erro": True, "msg": str(e)}

    # ==========================================
    # 1. PEDIDOS E ENTREGA (Ordens de Transporte)
    # ==========================================
    def consultar_ordens(self, payload):
        """Puxa a lista de pedidos, status de entrega, frete, nota fiscal (via incluirInfo), etc."""
        payload = dict(payload)
        payload.setdefault("incluirInfo", True)
        return self._post("webServiceGetOrdem", payload)

    def consultar_ordem_unica(self, id_ordem):
        """Puxa uma ordem específica pelo id/número, com todas as informações."""
        return self._post("webServiceGetOrdem", {"ordem": str(id_ordem), "incluirInfo": True})

    def consultar_historico(self, payload):
        """Rastreio e histórico do que aconteceu com a ordem"""
        return self._post("webServiceGetOrdemHistorico", payload)

    # ==========================================
    # 2. DADOS DO CLIENTE (Nome, Endereço, etc)
    # ==========================================
    def consultar_cadastro(self, payload):
        """Busca o cadastro principal do cliente/remetente/destinatário"""
        payload = dict(payload)
        payload.setdefault("incluirInfo", True)
        return self._post("webServiceGetCadastro", payload)

    def consultar_info_cadastro(self, payload):
        """Busca informações adicionais do cadastro"""
        return self._post("webServiceGetInfoCadastro", payload)

    # ==========================================
    # 3. CONTATO (Email, Telefone do Cliente)
    # ==========================================
    def consultar_contato(self, payload):
        """Busca meios de contato vinculados ao cliente"""
        return self._post("webServiceGetContato", payload)

    # ==========================================
    # 4. NOTA FISCAL E DOCUMENTOS
    # ==========================================
    def consultar_emissao(self, payload):
        """Puxa os dados fiscais / emissão da nota"""
        return self._post("webServiceGetEmissao", payload)

    def consultar_anexos_ordem(self, payload):
        """Puxa os anexos da ordem (XML da Nota, PDF da etiqueta, etc)"""
        return self._post("webServiceGetAnexosOrdem", payload)


# ==========================================
# TESTANDO A PARADA
# ==========================================
if __name__ == "__main__":
    import os
    api = EShipAPI(os.environ["ESHIP_API_KEY"])

    print("[*] Testando Endpoint de Ordens (Pedidos)...")
    pedidos = api.consultar_ordens({"periodoLancamento": 10004, "statusOrdem": 1})
    print(pedidos)
