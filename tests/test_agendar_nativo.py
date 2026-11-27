# SPDX-FileCopyrightText: 2026 Leandro Garcia
# SPDX-License-Identifier: MIT
import importlib.util
import json
from pathlib import Path
import plistlib
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from whatsapp_local import agendar, app_macos
from whatsapp_local.modelo import ErroFonte


class AgendadorNativo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = SimpleNamespace(existe=True, caminho=str(Path(self.tmp.name) / "config com espaço.json"),
                                   pasta_dados=self.tmp.name, contas={"pessoal": {"fonte": "wacli"}},
                                   sync={"conversas": [{"conversa": "Pessoa"}]})

    def test_intervalo_e_acoes_invalidas_nao_executam_nada(self):
        with patch.object(agendar, "_rodar") as rodar:
            for minutos in (0, -1, 1441, True):
                with self.assertRaises(ErroFonte):
                    agendar.agendar(self.cfg, minutos, True, False)
            with self.assertRaises(ErroFonte):
                agendar.agendar(self.cfg, 30, True, True)
        rodar.assert_not_called()

    def test_coleta_e_sync_nao_compartilham_identificador(self):
        self.assertNotEqual(agendar.identificador("sync"), agendar.identificador("coletar"))
        self.assertNotEqual(app_macos.caminho_app("sync"), app_macos.caminho_app("coletar"))
        a = plistlib.loads(agendar.plist_launchd("/Apps/Coleta & teste.app", 30, self.tmp.name, "coletar").encode())
        self.assertEqual(a["Label"], "io.github.whatsapp-local.coletar")
        self.assertEqual(a["StartInterval"], 1800)
        self.assertIn("Coleta & teste.app", a["ProgramArguments"][-1])

    def test_windows_xml_sem_senha_e_com_escopo_usuario(self):
        xml = ET.fromstring(agendar.xml_windows(self.cfg, 30, "coletar"))
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        self.assertEqual(xml.findtext("t:Triggers/t:TimeTrigger/t:Repetition/t:Interval", namespaces=ns), "PT30M")
        self.assertEqual(xml.findtext("t:Principals/t:Principal/t:LogonType", namespaces=ns), "InteractiveToken")
        self.assertEqual(xml.findtext("t:Principals/t:Principal/t:RunLevel", namespaces=ns), "LeastPrivilege")
        args = xml.findtext("t:Actions/t:Exec/t:Arguments", namespaces=ns)
        self.assertIn("--tarefa coletar", args)
        self.assertIn("config com espaço.json", args)
        self.assertNotIn("Password", ET.tostring(xml, encoding="unicode"))

    def test_windows_cria_com_xml_temporario_e_o_remove(self):
        caminhos = []
        def rodar(args, **kw):
            if "/Create" in args:
                p = Path(args[args.index("/XML") + 1]);caminhos.append(p)
                xml = p.read_text(encoding="utf-16")
                self.assertIn("encoding='utf-16'", xml)
                self.assertIn("--tarefa coletar", xml)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        with patch.object(agendar, "_rodar", side_effect=rodar):
            agendar._windows(self.cfg, 30, True, False, "coletar", False)
        self.assertTrue(caminhos)
        self.assertFalse(caminhos[0].exists())

    def test_windows_nao_reporta_instalado_apos_falha(self):
        with patch.object(agendar, "_rodar", return_value=SimpleNamespace(returncode=1, stdout="", stderr="acesso negado")):
            with self.assertRaises(ErroFonte):
                agendar._windows(self.cfg, 30, True, False, "sync", False)

    def test_cron_preserva_jobs_alheios_e_nao_duplica(self):
        antigo = "0 9 * * * outro-comando\n*/30 * * * * velho # whatsapp-local:coletar\n"
        respostas = [SimpleNamespace(returncode=0, stdout=antigo, stderr=""),
                     SimpleNamespace(returncode=0, stdout="", stderr="")]
        with patch("shutil.which", return_value="crontab"), patch.object(agendar, "_rodar", side_effect=respostas) as rodar:
            agendar._cron(self.cfg, 30, True, False, "coletar", False)
        novo = rodar.call_args.kwargs["input"]
        self.assertIn("0 9 * * * outro-comando", novo)
        self.assertEqual(novo.count("# whatsapp-local:coletar"), 1)
        self.assertNotIn("velho", novo)
        self.assertIn("--tarefa coletar", novo)

    def test_cron_remove_so_o_tipo_escolhido(self):
        antigo = "a # whatsapp-local:sync\nb # whatsapp-local:coletar\n"
        with patch("shutil.which", return_value="crontab"), patch.object(agendar, "_rodar", side_effect=[
                SimpleNamespace(returncode=0, stdout=antigo, stderr=""), SimpleNamespace(returncode=0, stdout="", stderr="")]) as rodar:
            agendar._cron(self.cfg, 30, False, True, "coletar", False)
        self.assertEqual(rodar.call_args.kwargs["input"], "a # whatsapp-local:sync\n")

    def test_systemd_instala_e_remove_so_a_tarefa_escolhida(self):
        with patch.object(agendar, "_systemd_disponivel", return_value=True), patch.object(
                agendar.os.path, "expanduser", return_value=self.tmp.name), patch.object(
                agendar, "_rodar", return_value=SimpleNamespace(returncode=0, stdout="", stderr="")):
            for tarefa in ("coletar", "sync"):
                agendar._linux(self.cfg, 30, True, False, self.tmp.name, tarefa)
            coleta = Path(self.tmp.name) / "whatsapp-local-coletar.service"
            self.assertIn("--tarefa", coleta.read_text())
            self.assertIn("coletar", coleta.read_text())
            agendar._linux(self.cfg, 30, False, True, self.tmp.name, "coletar")
            self.assertFalse(coleta.exists())
            self.assertTrue((Path(self.tmp.name) / "whatsapp-local-sync.timer").exists())

    def test_cron_escapa_percentual_do_caminho(self):
        with patch("shutil.which", return_value="crontab"), patch.object(agendar, "_rodar", side_effect=[
                SimpleNamespace(returncode=0, stdout="", stderr=""), SimpleNamespace(returncode=0, stdout="", stderr="")]) as rodar, patch.object(
                agendar, "comando", return_value=["/pasta%teste/python", "wa", "coletar"]):
            agendar._cron(self.cfg, 30, True, False, "coletar", False)
        self.assertIn("pasta\\%teste", rodar.call_args.kwargs["input"])

    def test_systemd_escapa_caminhos_e_sem_shell(self):
        self.assertIn("%%", agendar._systemd_arg("/uma pasta/%dados"))
        self.assertIn("$$", agendar._systemd_arg("/uma pasta/$dados"))
        cmd = agendar.comando(self.cfg, "coletar")
        self.assertEqual(cmd[-2:], ["--tarefa", "coletar"])
        self.assertIn(self.cfg.caminho, cmd)

    def test_falta_configuracao_impede_instalacao(self):
        self.cfg.contas = {}
        with self.assertRaises(ErroFonte):
            agendar.agendar(self.cfg, 30, True, False, "coletar")
        self.cfg.sync = {}
        with self.assertRaises(ErroFonte):
            agendar.agendar(self.cfg, 30, True, False, "sync")

    def test_runner_registra_codigo_real_sem_conversa(self):
        p = Path(__file__).resolve().parents[1] / "scripts/rodar_agendado.py"
        spec = importlib.util.spec_from_file_location("runner", p)
        runner = importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
        with patch.object(runner, "Config", return_value=self.cfg), patch.object(
                runner.subprocess, "run", return_value=SimpleNamespace(returncode=7)) as rodar:
            self.assertEqual(runner.executar(self.cfg.caminho, "coletar"), 7)
        d = json.loads((Path(self.tmp.name) / "logs/coletar-resultado.json").read_text())
        self.assertEqual(d["codigo"], 7)
        self.assertIn("terminado_em", d)
        self.assertNotIn("shell", rodar.call_args.kwargs)
