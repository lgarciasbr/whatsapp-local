# SPDX-FileCopyrightText: 2026 Leandro Garcia
# SPDX-License-Identifier: MIT
"""Contrato JSON v1 para consumidores da CLI. Sem conhecimento de aplicações clientes."""
import os

from . import exportar, sync
from .config import expandir
from .modelo import ErroFonte
from .trava import trava

VERSAO = 1


def validar(pedido, cfg):
    if not isinstance(pedido, dict) or pedido.get("versao") != VERSAO:
        raise ErroFonte("O pedido deve ser um objeto com versao: 1.")
    itens = pedido.get("conversas")
    if not isinstance(itens, list) or not itens or len(itens) > 1000:
        raise ErroFonte("Informe de 1 a 1000 conversas no lote.")
    refs, destinos = set(), set()
    for item in itens:
        if not isinstance(item, dict):
            raise ErroFonte("Cada conversa do lote deve ser um objeto.")
        for campo in ("ref", "conta", "conversa", "destino", "pasta"):
            if not isinstance(item.get(campo), str) or not item[campo].strip():
                raise ErroFonte(f"Falta {campo} na conversa do lote.")
        cfg.conta(item["conta"])
        if item["ref"] in refs:
            raise ErroFonte("ref duplicada no lote.")
        refs.add(item["ref"])
        # Uma pasta de saída deve ser um único componente, nunca um caminho.
        pasta = item["pasta"]
        if pasta in (".", "..") or "/" in pasta or "\\" in pasta or exportar.limpa_nome(pasta) != pasta:
            raise ErroFonte("pasta inválida no lote; use destino para o caminho e pasta para o nome.")
        destino = os.path.realpath(os.path.join(expandir(item["destino"]), pasta))
        if destino in destinos:
            raise ErroFonte("Duas conversas apontam para a mesma pasta de saída.")
        destinos.add(destino)
        dias = item.get("dias", cfg.sync.get("dias", 30))
        if type(dias) is not int or dias < 1:
            raise ErroFonte("dias deve ser um inteiro positivo.")
    if "forcar" in pedido and type(pedido["forcar"]) is not bool:
        raise ErroFonte("forcar deve ser booleano.")
    return itens


def catalogo(cfg, contas, log):
    """Atualiza cada conta uma vez e entrega conversas e índice telefone → ids."""
    nomes = list(dict.fromkeys(contas or cfg.contas))
    for nome in nomes:
        cfg.conta(nome)
    saida = []
    with trava(os.path.join(cfg.pasta_dados, "sync.lock")):
        ctx = sync.Contexto(cfg, sync.preparar_espelhos(cfg, log, contas=nomes))
        for nome in nomes:
            try:
                fonte = ctx.fonte(nome)
                saida.append({"nome": nome, "fonte": fonte.tipo,
                              "conversas": ctx.conversas(nome),
                              "telefones": {n: sorted(ids) for n, ids in fonte.indice_telefones().items()}})
            except (ErroFonte, OSError) as e:
                saida.append({"nome": nome, "erro": str(e)})
    return {"versao": VERSAO, "contas": saida}


def executar(cfg, pedido, log):
    itens = validar(pedido, cfg)  # valida o lote inteiro antes da rede ou escrita
    with trava(os.path.join(cfg.pasta_dados, "sync.lock")):
        ctx = sync.Contexto(cfg, sync.preparar_espelhos(cfg, log, contas=[i["conta"] for i in itens]))
        saida = []
        for item in itens:
            r = {"ref": item["ref"], "conta": item["conta"], "conversa": item["conversa"]}
            try:
                conv = sync.resolver(ctx, ctx.estado, item["conta"], item["conversa"])
                resultado = sync.processar(ctx, item["conta"], conv, expandir(item["destino"]),
                                          item["pasta"], item.get("nome"),
                                          item.get("dias", int(cfg.sync.get("dias") or 30)), log,
                                          forcar=pedido.get("forcar", False))
                r.update(estado="ok", resultado=resultado)
                if resultado and (resultado.get("falhas_download") or resultado.get("falhas_transcricao")):
                    r["estado"] = "parcial"
            except Exception as e:
                r.update(estado="erro", erro=str(e))
            saida.append(r)
        ctx.estado.salvar()
    return {"versao": VERSAO, "resultados": saida}
