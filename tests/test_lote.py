# SPDX-FileCopyrightText: 2026 Leandro Garcia
# SPDX-License-Identifier: MIT
import contextlib
import io
import json
import os
from pathlib import Path
from unittest.mock import patch

from tests.base import AGORA, DIA, Caso
from whatsapp_local import lote
from whatsapp_local.cli import main
from whatsapp_local.modelo import ErroFonte

JID = "111111111111111@lid"


class Lote(Caso):
    def setUp(self):
        super().setUp()
        self.waha.chats = [{"id": JID, "name": "Pessoa", "ts": AGORA - DIA}]
        self.waha.msg(JID, "M1", AGORA - DIA, corpo="mensagem de teste")
        self.waha.lids = [{"lid": JID, "pn": "554891234567@c.us"}]
        self.cfg = self.config()
        self.pedido = {"versao": 1, "conversas": [
            {"ref": "p1", "conta": "trabalho", "conversa": JID,
             "destino": os.path.join(self.tmp, "Notas"), "pasta": "Pessoa"}]}

    def test_catalogo_e_lote_sem_crm_nem_sync_configurados(self):
        cat = lote.catalogo(self.cfg, ["trabalho"], lambda *_: None)
        self.assertEqual(cat["versao"], 1)
        self.assertIn(JID, cat["contas"][0]["telefones"]["5548991234567"])
        antes = Path(self.cfg.caminho).read_text()
        r = lote.executar(self.cfg, self.pedido, lambda *_: None)
        self.assertEqual(r["resultados"][0]["estado"], "ok")
        self.assertEqual(Path(self.cfg.caminho).read_text(), antes)
        p = os.path.join(self.tmp, "Notas", "Pessoa", "Mensagens.json")
        self.assertEqual(json.loads(Path(p).read_text())[0]["wid"], "M1")
        lote.executar(self.cfg, self.pedido, lambda *_: None)
        self.assertEqual(len(json.loads(Path(p).read_text())), 1)

    def test_invalidos_nao_escrevem_nem_leem_a_rede(self):
        for campo, valor in [("pasta", "../fuga"), ("dias", -1), ("conta", "ausente")]:
            with self.subTest(campo=campo):
                p = json.loads(json.dumps(self.pedido))
                p["conversas"][0][campo] = valor
                self.waha.pedidos.clear()
                with self.assertRaises(ErroFonte):
                    lote.executar(self.cfg, p, lambda *_: None)
                self.assertEqual(self.waha.pedidos, [])

    def test_pasta_duplicada_recusa_lote_inteiro(self):
        p = self.pedido
        p["conversas"].append(dict(p["conversas"][0], ref="outra"))
        with self.assertRaises(ErroFonte):
            lote.executar(self.cfg, p, lambda *_: None)

    def test_falha_parcial_nao_e_sucesso(self):
        with patch("whatsapp_local.sync.operacoes.baixar", return_value=(0, 0, 1)):
            r = lote.executar(self.cfg, self.pedido, lambda *_: None)
        self.assertEqual(r["resultados"][0]["estado"], "parcial")

    def test_uma_conta_com_erro_nao_para_a_outra(self):
        self.waha.chats.append({"id": "222@lid", "name": "Pessoa 2", "ts": AGORA})
        self.waha.msg("222@lid", "M2", AGORA, corpo="oi")
        p = self.pedido
        p["conversas"].insert(0, dict(p["conversas"][0], ref="ruim", conversa="inexistente", pasta="Outra"))
        r = lote.executar(self.cfg, p, lambda *_: None)
        self.assertEqual([i["estado"] for i in r["resultados"]], ["erro", "ok"])

    def test_bloqueia_mistura_de_conversa_na_mesma_pasta(self):
        lote.executar(self.cfg, self.pedido, lambda *_: None)
        self.waha.chats.append({"id": "222@lid", "name": "Outra pessoa", "ts": AGORA})
        self.waha.msg("222@lid", "M2", AGORA, corpo="outra conversa")
        self.pedido["conversas"][0]["conversa"] = "222@lid"
        r = lote.executar(self.cfg, self.pedido, lambda *_: None)
        self.assertEqual(r["resultados"][0]["estado"], "erro")
        self.assertIn("outra conversa", r["resultados"][0]["erro"])
        p = Path(self.tmp) / "Notas/Pessoa/Mensagens.json"
        self.assertEqual([m["wid"] for m in json.loads(p.read_text())], ["M1"])

    def test_atualiza_uma_vez_por_conta_no_lote(self):
        from whatsapp_local.config import abrir_fonte
        fonte = abrir_fonte(self.cfg)
        fonte.tipo = "wacli"
        self.waha.chats.append({"id": "222@lid", "name": "Outra", "ts": AGORA})
        self.waha.msg("222@lid", "M2", AGORA, corpo="oi")
        self.pedido["conversas"].append(dict(self.pedido["conversas"][0], ref="p2", conversa="222@lid", pasta="Outra"))
        with patch("whatsapp_local.sync.abrir_fonte", return_value=fonte), patch.object(
                fonte, "atualizar", create=True) as atualizar:
            r = lote.executar(self.cfg, self.pedido, lambda *_: None)
        atualizar.assert_called_once()
        self.assertEqual([i["estado"] for i in r["resultados"]], ["ok", "ok"])

    def test_config_legado_recusa_sem_alterar_transcripts(self):
        from whatsapp_local import sync
        self.cfg.sync["obsidian_crm"] = {"vault": "nao-ler"}
        with self.assertRaisesRegex(ErroFonte, "integração antiga"):
            sync.executar(self.cfg, log=lambda *_: None)

    def test_cli_json_limpo_com_entrada_stdin(self):
        out = io.StringIO()
        with patch("sys.stdin", io.StringIO(json.dumps(self.pedido))), contextlib.redirect_stdout(out):
            main(["--config", self.cfg.caminho, "lote", "--lista", "-"])
        self.assertEqual(json.loads(out.getvalue())["resultados"][0]["estado"], "ok")
