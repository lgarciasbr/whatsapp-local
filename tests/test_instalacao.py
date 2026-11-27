# SPDX-FileCopyrightText: 2026 Leandro Garcia
# SPDX-License-Identifier: MIT
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from whatsapp_local import diagnostico

RAIZ = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("instalador_wa", RAIZ / "instalar.py")
instalador = importlib.util.module_from_spec(spec)
spec.loader.exec_module(instalador)


class Instalacao(unittest.TestCase):
    def test_launcher_windows_sem_symlink(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(instalador.sys, "platform", "win32"), patch.object(
                instalador.os.path, "expanduser", return_value=tmp), patch.object(instalador.os, "symlink") as symlink:
            instalador.comando()
            arquivo = Path(tmp) / "wa.cmd"
            self.assertTrue(arquivo.exists())
            self.assertIn("%*", arquivo.read_text())
            self.assertIn("DisableDelayedExpansion", arquivo.read_text())
            symlink.assert_not_called()

    def test_nao_agenda_instalacao_incompleta(self):
        with patch("whatsapp_local.config.Config"), patch.object(diagnostico, "conferir", return_value={
                "ok": False, "verificacoes": [{"item": "modelo", "ok": False, "detalhe": "ausente"}]}), patch(
                "whatsapp_local.agendar.agendar") as agendar:
            self.assertFalse(instalador.conferir())
            agendar.assert_not_called()

    def test_nao_agenda_sem_confirmacao(self):
        cfg = SimpleNamespace(contas={"pessoal": {"fonte": "wacli"}}, sync={})
        with patch("whatsapp_local.config.Config", return_value=cfg), patch.object(diagnostico, "conferir", return_value={
                "ok": True, "verificacoes": []}), patch.object(instalador, "sim", return_value=False), patch(
                "whatsapp_local.agendar.agendar") as agendar:
            self.assertTrue(instalador.conferir())
            agendar.assert_not_called()

    def test_confirma_instalacao_de_coleta_30_minutos(self):
        cfg = SimpleNamespace(contas={"pessoal": {"fonte": "wacli"}}, sync={})
        with patch("whatsapp_local.config.Config", return_value=cfg), patch.object(diagnostico, "conferir", return_value={
                "ok": True, "verificacoes": []}), patch.object(instalador, "sim", return_value=True), patch(
                "whatsapp_local.agendar.agendar") as agendar:
            instalador.conferir()
            agendar.assert_called_once_with(cfg, 30, True, False, tarefa="coletar")

    def test_diagnostico_nao_confunde_tarefa_registrada_com_execucao(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = SimpleNamespace(existe=True, contas={}, whisper={}, pasta_dados=tmp)
            with patch.object(diagnostico.transcricao, "faltando", return_value=[]), patch.object(
                    diagnostico.transcricao, "modelo", return_value="modelo.bin"), patch.object(
                    diagnostico.agendar, "agendar", return_value=True):
                self.assertFalse(diagnostico.conferir(cfg, tarefa="coletar")["ok"])
                logs = Path(tmp) / "logs";logs.mkdir()
                (logs / "coletar-resultado.json").write_text(json.dumps({"codigo": 0, "terminado_em": "hoje"}))
                # Sem conta configurada continua pendente, mesmo com resultado antigo bom.
                self.assertFalse(diagnostico.conferir(cfg, tarefa="coletar")["ok"])

    def test_diagnostico_wacli_verifica_conexao_sem_expor_identidade(self):
        fonte = SimpleNamespace(tipo="wacli", store="pasta", executavel="wacli")
        cfg = SimpleNamespace(existe=True, contas={"pessoal": {}}, whisper={})
        r = SimpleNamespace(returncode=0, stdout=json.dumps({"data": {"authenticated": True, "connected": True,
                                                                            "phone": "NAO-EXIBIR"}}))
        with patch.object(diagnostico.transcricao, "faltando", return_value=[]), patch.object(
                diagnostico.transcricao, "modelo", return_value="modelo.bin"), patch.object(
                diagnostico, "abrir_fonte", return_value=fonte), patch.object(diagnostico.subprocess, "run", return_value=r):
            resultado = diagnostico.conferir(cfg, conectar=True)
        self.assertTrue(resultado["ok"])
        self.assertNotIn("NAO-EXIBIR", json.dumps(resultado))
