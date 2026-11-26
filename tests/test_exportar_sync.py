# SPDX-FileCopyrightText: 2026 Leandro Garcia
# SPDX-License-Identifier: MIT
import json
import os
import unittest

from tests.base import AGORA, DIA, Caso
from whatsapp_local import exportar, operacoes, sync
from whatsapp_local.config import abrir_fonte
from whatsapp_local.trava import Ocupado, trava

FULANA = "111111111111111@lid"
BELTRANO = "333333333333333@lid"
GRUPO = "120363000000000001@g.us"


def ler(caminho):
    with open(caminho, encoding="utf-8") as f:
        return f.read()



class Exportacao(Caso):
    def setUp(self):
        super().setUp()
        self.waha.chats = [{"id": FULANA, "name": "Fulana de Tal", "ts": AGORA - DIA}]
        self.waha.msg(FULANA, "3A01", AGORA - 40 * DIA, corpo="mensagem antiga")
        self.audio = self.waha.msg(FULANA, "3A02", AGORA - 2 * DIA, tipo="ptt", duration="5", mimetype="audio/ogg")
        self.waha.arquivos = {self.audio: b"OggS"}
        self.fonte = abrir_fonte(self.config())
        self.base = os.path.join(self.tmp, "Notas")

    def exportar(self, dias=None):
        conv = self.fonte.conversas()[0]
        msgs = self.fonte.mensagens(FULANA, AGORA - dias * DIA if dias else None)
        operacoes.transcrever(self.fonte, msgs, {}, log=lambda *_: None)
        regs = operacoes.registros(self.fonte, conv, msgs, {})
        return exportar.exportar(regs, FULANA, self.base, "Privado - Fulana de Tal", "Conversa privada com Fulana de Tal")

    def test_janela_curta_nao_apaga_historico(self):
        self.exportar()
        self.waha.mensagens[FULANA] = [m for m in self.waha.mensagens[FULANA] if "3A01" not in m["id"]]  # sumiu da fonte
        r = self.exportar(dias=30)
        md = ler(os.path.join(r["pasta"], "Transcript - Conversa privada com Fulana de Tal.md"))
        self.assertIn("mensagem antiga", md)
        self.assertIn("transcrição de 3A02.opus", md)
        self.assertEqual(sorted(os.listdir(os.path.join(r["pasta"], "Anexos"))), ["2026-09-19 - 3A02.ogg"])

    def test_mantem_data_e_anexo_ja_exportados(self):
        r = self.exportar()
        dados = os.path.join(r["pasta"], "Mensagens.json")
        regs = json.loads(ler(dados))
        regs[0]["data"] = "2026-08-12 10:00"  # data exata vinda de outra fonte
        regs[1]["anexo_exportado"] = "nome-antigo.ogg"
        os.rename(os.path.join(r["pasta"], "Anexos", "2026-09-19 - 3A02.ogg"), os.path.join(r["pasta"], "Anexos", "nome-antigo.ogg"))
        with open(dados, "w") as f:
            json.dump(regs, f)
        self.exportar()
        regs = json.loads(ler(dados))
        self.assertEqual(regs[0]["data"], "2026-08-12 10:00")
        self.assertEqual(os.listdir(os.path.join(r["pasta"], "Anexos")), ["nome-antigo.ogg"])

    def test_nao_sobrescreve_transcript_sem_mensagens_json(self):
        pasta = os.path.join(self.base, "Privado - Fulana de Tal")
        os.makedirs(pasta)
        with open(os.path.join(pasta, "Transcript - Conversa privada com Fulana de Tal.md"), "w") as f:
            f.write("feito à mão")
        with self.assertRaises(exportar.ErroExportacao):
            self.exportar()
        self.assertEqual(ler(os.path.join(pasta, "Transcript - Conversa privada com Fulana de Tal.md")), "feito à mão")


class Sync(Caso):
    def setUp(self):
        super().setUp()
        w = self.waha
        w.chats = [{"id": FULANA, "name": "Fulana de Tal", "ts": AGORA - DIA},
                   {"id": BELTRANO, "name": "Beltrano", "ts": AGORA - DIA},
                   {"id": "444@lid", "name": "Beltrano Lima", "ts": AGORA - DIA},
                   {"id": GRUPO, "name": "Equipe Projeto", "ts": AGORA - DIA}]
        for chat in (FULANA, BELTRANO, "444@lid", GRUPO):
            w.msg(chat, "M" + chat[:3], AGORA - DIA, corpo=f"oi de {chat}")
        w.lids = [{"lid": FULANA, "pn": "554891234567@c.us"}]

    def test_incremental_revalida_nova_mensagem_diaria_e_forcada(self):
        from unittest import mock
        cfg = self.config(sync={"destino": os.path.join(self.tmp, "Notas"),
                                "conversas": [{"conversa": "Fulana de Tal"}]})
        rodar = lambda: sync.executar(cfg, log=lambda *_: None)
        rodar()
        pasta = os.path.join(self.tmp, "Notas", "Privado - Fulana de Tal")
        md = os.path.join(pasta, "Transcript - Conversa privada com Fulana de Tal.md")
        antes = os.stat(md).st_mtime_ns
        self.waha.pedidos.clear()
        rodar()
        self.assertFalse(any("/messages" in p for p in self.waha.pedidos))
        self.assertEqual(antes, os.stat(md).st_mtime_ns)
        self.waha.msg(FULANA, "NOVA", AGORA - 60, corpo="nova mensagem")
        self.waha.chats[0]["ts"] = AGORA - 60
        rodar()
        self.assertIn("nova mensagem", ler(md))
        self.waha.pedidos.clear()
        with mock.patch("time.time", return_value=AGORA + 86401):
            rodar()
        self.assertTrue(any("/messages" in p for p in self.waha.pedidos))
        self.waha.pedidos.clear()
        cfg.sync["forcar"] = True
        mtime = os.stat(md).st_mtime_ns
        rodar()
        self.assertTrue(any("/messages" in p for p in self.waha.pedidos))
        self.assertEqual(mtime, os.stat(md).st_mtime_ns)  # conteúdo igual: não regrava
        cfg.sync["forcar"] = False
        os.unlink(md)
        rodar()
        self.assertTrue(os.path.isfile(md))

    def test_falha_nao_marca_conversa_como_verificada(self):
        from unittest import mock
        cfg = self.config(sync={"destino": os.path.join(self.tmp, "Notas"),
                                "conversas": [{"conversa": "Fulana de Tal"}]})
        with mock.patch("whatsapp_local.exportar.exportar", side_effect=OSError("disco cheio")):
            r = sync.executar(cfg, log=lambda *_: None)
        self.assertEqual(r[0][0], "erro")
        self.waha.pedidos.clear()
        sync.executar(cfg, log=lambda *_: None)
        self.assertTrue(any("/messages" in p for p in self.waha.pedidos))

    def test_por_nome_fixa_o_id(self):
        cfg = self.config(sync={"destino": os.path.join(self.tmp, "Notas"),
                                "conversas": [{"conversa": "Fulana de Tal"}, {"conversa": "Equipe Projeto"}]})
        r = sync.executar(cfg, log=lambda *_: None)
        self.assertEqual([t for t, _, _ in r], ["ok", "ok"])
        # dados privados: só o usuário lê
        self.assertEqual(os.stat(cfg.pasta_dados).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(os.path.join(cfg.pasta_dados, "sync-estado.json")).st_mode & 0o777, 0o600)
        self.assertTrue(os.path.isdir(os.path.join(self.tmp, "Notas", "Grupo Equipe Projeto")))
        self.waha.chats[0]["name"] = "Fulana T."  # o nome mudou no WhatsApp: segue pelo id gravado
        r = sync.executar(cfg, log=lambda *_: None)
        self.assertEqual(r[0][0], "ok")

    def test_nome_ambiguo_vira_erro_sem_parar_os_outros(self):
        cfg = self.config(sync={"destino": os.path.join(self.tmp, "Notas"),
                                "conversas": [{"conversa": "beltr"}, {"conversa": "Fulana de Tal"}]})
        r = sync.executar(cfg, log=lambda *_: None)
        self.assertEqual([t for t, _, _ in r], ["erro", "ok"])
        self.assertIn("Mais de uma conversa", r[0][2])

    def test_sem_nada_configurado_avisa(self):
        from whatsapp_local.modelo import ErroFonte
        with self.assertRaisesRegex(ErroFonte, "Nada configurado"):
            sync.executar(self.config(sync={"dias": 14}), log=lambda *_: None)

    def test_trava(self):
        cfg = self.config()
        with trava(os.path.join(cfg.pasta_dados, "sync.lock")):
            with self.assertRaises(Ocupado):
                with trava(os.path.join(cfg.pasta_dados, "sync.lock")):
                    pass


if __name__ == "__main__":
    unittest.main()
