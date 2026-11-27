# SPDX-FileCopyrightText: 2026 Leandro Garcia
# SPDX-License-Identifier: MIT
"""Coleta e sync independentes: launchd, systemd/cron ou Agendador de Tarefas."""
import datetime
import getpass
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from . import app_macos
from .modelo import ErroFonte

ROTULO = "io.github.whatsapp-local.sync"
SYSTEMD = "whatsapp-local-sync"
TAREFAS = ("coletar", "sync")


def identificador(tarefa):
    return ROTULO if tarefa == "sync" else "io.github.whatsapp-local.coletar"


def comando(cfg=None, tarefa="sync"):
    raiz = Path(__file__).resolve().parents[1]
    if cfg is None:  # compatibilidade para consumidores do gerador antigo
        return [sys.executable, str(raiz / "wa"), tarefa]
    return [sys.executable, str(raiz / "scripts/rodar_agendado.py"),
            "--config", cfg.caminho, "--tarefa", tarefa]


def _rodar(args, **kw):
    try:
        r = subprocess.run(args, capture_output=True, text=True, **kw)
    except OSError as e:
        raise ErroFonte(f"Não consegui executar {args[0]}: {type(e).__name__}.")
    return r


def _exigir(r, operacao):
    if r.returncode:
        raise ErroFonte(f"Falha ao {operacao}: {(r.stderr or r.stdout).strip()[:800]}")


def agendar(cfg, minutos, instalar, remover, tarefa="sync", status=False):
    if tarefa not in TAREFAS or type(minutos) is not int or not 1 <= minutos <= 1440:
        raise ErroFonte("Tarefa inválida ou intervalo fora de 1 a 1440 minutos.")
    if sum(bool(v) for v in (instalar, remover, status)) > 1:
        raise ErroFonte("Escolha instalar, remover ou status, sem combinar operações.")
    if instalar:
        if not cfg.existe:
            raise ErroFonte("Configure as contas antes de instalar o agendamento.")
        if tarefa == "coletar" and not any(c.get("fonte") == "wacli" for c in cfg.contas.values()):
            raise ErroFonte("A coleta agendada exige uma conta wacli configurada.")
        if tarefa == "sync" and not cfg.sync.get("conversas"):
            raise ErroFonte("Configure sync.conversas antes de agendar a exportação.")
    if any("\n" in s or "\r" in s for s in comando(cfg, tarefa) + list(_ambiente(cfg).values())):
        raise ErroFonte("Caminhos e ambiente do agendamento não podem conter quebras de linha.")
    logs = os.path.join(cfg.pasta_dados, "logs")
    if sys.platform == "darwin":
        return _launchd(cfg, minutos, instalar, remover, logs, tarefa, status)
    if sys.platform.startswith("linux"):
        return _linux(cfg, minutos, instalar, remover, logs, tarefa, status)
    if sys.platform == "win32":
        return _windows(cfg, minutos, instalar, remover, tarefa, status)
    raise ErroFonte("Agendamento disponível em macOS, Linux e Windows.")


def _ambiente(cfg):
    return {"PATH": os.environ.get("PATH", os.defpath), "WA_CONFIG": cfg.caminho}


def _xml(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def plist_launchd(app, minutos, logs, tarefa="sync"):
    args = "".join(f"\t\t<string>{_xml(a)}</string>\n" for a in ["/usr/bin/open", "-g", "-j", app])
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>{identificador(tarefa)}</string>
<key>ProgramArguments</key><array>
{args}</array>
<key>RunAtLoad</key><true/>
<key>StartInterval</key><integer>{minutos * 60}</integer>
<key>StandardErrorPath</key><string>{_xml(os.path.join(logs, tarefa + "-launchd.log"))}</string>
</dict></plist>
'''


def _launchd(cfg, minutos, instalar, remover, logs, tarefa="sync", status=False):
    rotulo = identificador(tarefa)
    plist = os.path.expanduser(f"~/Library/LaunchAgents/{rotulo}.plist")
    app = app_macos.caminho_app(tarefa)
    if status:
        ativo = _rodar(["launchctl", "list", rotulo]).returncode == 0
        print(f"{tarefa}: " + ("registrado no launchd" if ativo else "não registrado no launchd"))
        return ativo
    if remover:
        carregado = _rodar(["launchctl", "list", rotulo]).returncode == 0
        r = _rodar(["launchctl", "unload", "-w", plist])
        if carregado:
            _exigir(r, "desativar agendamento no launchd")
        if os.path.exists(plist):
            os.unlink(plist)
        app_macos.remover(app)
        print(f"Removido agendamento de {tarefa}.")
        return True
    linha = app_macos.comando_shell(comando(cfg, tarefa), _ambiente(cfg), logs)
    conteudo = plist_launchd(app, minutos, logs, tarefa)
    if not instalar:
        print(f"# {plist}\n{conteudo}\n# {app} executa:\n{linha}")
        return False
    os.makedirs(logs, mode=0o700, exist_ok=True)
    app_macos.criar(linha, app, tarefa=tarefa)
    os.makedirs(os.path.dirname(plist), exist_ok=True)
    with open(plist, "w", encoding="utf-8") as f:
        f.write(conteudo)
    _rodar(["launchctl", "unload", plist])
    _exigir(_rodar(["launchctl", "load", "-w", plist]), "registrar no launchd")
    print(f"{tarefa}: instalado a cada {minutos} min. Permita acesso às pastas se o macOS solicitar.")
    return True


def _systemd_disponivel():
    return bool(shutil.which("systemctl") and _rodar(["systemctl", "--user", "show-environment"]).returncode == 0)


def _systemd_arg(a):
    # O systemd expande % e $, mesmo dentro de aspas. Não é um comando de shell.
    return json.dumps(a, ensure_ascii=False).replace("%", "%%").replace("$", "$$")


def _linux(cfg, minutos, instalar, remover, logs, tarefa="sync", status=False):
    nome = "whatsapp-local-" + ("sync" if tarefa == "sync" else "coletar")
    pasta = os.path.expanduser("~/.config/systemd/user")
    servico, timer = (os.path.join(pasta, nome + s) for s in (".service", ".timer"))
    disponivel = _systemd_disponivel()
    if not disponivel:
        if os.path.exists(timer):
            raise ErroFonte("Há um timer existente, mas o systemd de usuário está indisponível; não instale cron por cima.")
        return _cron(cfg, minutos, instalar, remover, tarefa, status)
    if status:
        ativo = (_rodar(["systemctl", "--user", "is-enabled", "--quiet", nome + ".timer"]).returncode == 0
                 and _rodar(["systemctl", "--user", "is-active", "--quiet", nome + ".timer"]).returncode == 0)
        print(f"{tarefa}: " + ("timer ativo" if ativo else "timer não ativo"))
        return ativo
    if remover:
        r = _rodar(["systemctl", "--user", "disable", "--now", nome + ".timer"])
        if os.path.exists(timer):
            _exigir(r, "desativar timer")
        for p in (servico, timer):
            if os.path.exists(p):
                os.unlink(p)
        _exigir(_rodar(["systemctl", "--user", "daemon-reload"]), "recarregar systemd")
        print(f"{tarefa}: timer removido.")
        return True
    cmd = " ".join(_systemd_arg(a) for a in comando(cfg, tarefa))
    env = "\n".join("Environment=" + json.dumps(k + "=" + v, ensure_ascii=False).replace("%", "%%")
                    for k, v in _ambiente(cfg).items())
    unit = f"[Unit]\nDescription=WhatsApp Local {tarefa}\n[Service]\nType=oneshot\n{env}\nExecStart={cmd}\n"
    tmr = (f"[Unit]\nDescription=WhatsApp Local {tarefa}\n[Timer]\nOnBootSec=1min\n"
           f"OnUnitActiveSec={minutos}min\n[Install]\nWantedBy=timers.target\n")
    if not instalar:
        print(f"# {servico}\n{unit}\n# {timer}\n{tmr}")
        return False
    os.makedirs(pasta, exist_ok=True)
    for p, c in ((servico, unit), (timer, tmr)):
        with open(p, "w", encoding="utf-8") as f:
            f.write(c)
    _exigir(_rodar(["systemctl", "--user", "daemon-reload"]), "recarregar systemd")
    _exigir(_rodar(["systemctl", "--user", "enable", "--now", nome + ".timer"]), "ativar timer")
    print(f"{tarefa}: timer instalado a cada {minutos} min.")
    return True


def _cron(cfg, minutos, instalar, remover, tarefa, status):
    if not shutil.which("crontab"):
        raise ErroFonte("Não encontrei systemd de usuário nem crontab. Instale/ative um agendador primeiro.")
    r = _rodar(["crontab", "-l"], env=dict(os.environ, LC_ALL="C"))
    if r.returncode and "no crontab" not in r.stderr.lower():
        raise ErroFonte("Não consegui consultar o crontab do usuário.")
    marcador = "# whatsapp-local:" + tarefa
    linhas = r.stdout.splitlines() if r.returncode == 0 else []
    if status:
        ativo = any(l.endswith(marcador) for l in linhas)
        print(f"{tarefa}: " + ("registrado no cron" if ativo else "não registrado no cron"))
        return ativo
    restantes = [l for l in linhas if not l.endswith(marcador)]
    if not remover:
        if minutos <= 60 and 60 % minutos == 0:
            horario = f"*/{minutos} * * * *" if minutos < 60 else "0 * * * *"
        elif minutos % 60 == 0 and 24 % (minutos // 60) == 0:
            horario = f"0 */{minutos // 60} * * *"
        else:
            raise ErroFonte("No cron use divisores de 60 minutos ou horas que dividam 24 (ex.: 30 ou 120).")
        env = " ".join(k + "=" + shlex.quote(v) for k, v in _ambiente(cfg).items())
        linha = (horario + " " + env + " " + shlex.join(comando(cfg, tarefa))).replace("%", "\\%") + " " + marcador
        if not instalar:
            print(linha)
            return False
        restantes.append(linha)
    _exigir(_rodar(["crontab", "-"], input="\n".join(restantes) + "\n"), "salvar crontab")
    print(f"{tarefa}: " + ("removido do cron" if remover else f"instalado no cron a cada {minutos} min"))
    return True


def xml_windows(cfg, minutos, tarefa):
    ns = "http://schemas.microsoft.com/windows/2004/02/mit/task"
    ET.register_namespace("", ns)
    task = ET.Element("{" + ns + "}Task", version="1.2")
    def el(pai, tag, valor=None, **attrs):
        e = ET.SubElement(pai, "{" + ns + "}" + tag, attrs)
        if valor is not None:
            e.text = str(valor)
        return e
    trigger = el(el(task, "Triggers"), "TimeTrigger")
    rep = el(trigger, "Repetition")
    el(rep, "Interval", f"PT{minutos}M")
    el(rep, "StopAtDurationEnd", "false")
    el(trigger, "StartBoundary", (datetime.datetime.now() + datetime.timedelta(minutes=1)).isoformat(timespec="seconds"))
    el(trigger, "Enabled", "true")
    principal = el(el(task, "Principals"), "Principal", id="Usuario")
    usuario = getpass.getuser()
    dominio = os.environ.get("USERDOMAIN")
    el(principal, "UserId", dominio + "\\" + usuario if dominio else usuario)
    el(principal, "LogonType", "InteractiveToken")
    el(principal, "RunLevel", "LeastPrivilege")
    settings = el(task, "Settings")
    for k, v in {"MultipleInstancesPolicy": "IgnoreNew", "DisallowStartIfOnBatteries": "false",
                 "StopIfGoingOnBatteries": "false", "StartWhenAvailable": "true",
                 "Enabled": "true", "ExecutionTimeLimit": "PT1H"}.items():
        el(settings, k, v)
    action = el(el(task, "Actions", Context="Usuario"), "Exec")
    cmd = comando(cfg, tarefa)
    el(action, "Command", cmd[0])
    el(action, "Arguments", subprocess.list2cmdline(cmd[1:]))
    el(action, "WorkingDirectory", str(Path(__file__).resolve().parents[1]))
    return ET.tostring(task, encoding="unicode", xml_declaration=True)


def _windows(cfg, minutos, instalar, remover, tarefa, status):
    nome = "WhatsApp Local - " + tarefa
    if status:
        ativo = _rodar(["schtasks", "/Query", "/TN", nome]).returncode == 0
        print(f"{tarefa}: " + ("tarefa registrada" if ativo else "tarefa não registrada"))
        return ativo
    if remover:
        existente = _rodar(["schtasks", "/Query", "/TN", nome])
        if existente.returncode == 0:
            _exigir(_rodar(["schtasks", "/Delete", "/TN", nome, "/F"]), "remover tarefa")
        print(f"{tarefa}: removido ou já ausente.")
        return True
    xml = xml_windows(cfg, minutos, tarefa)
    if not instalar:
        print(xml)
        return False
    fd, caminho = tempfile.mkstemp(suffix=".xml")
    try:
        with os.fdopen(fd, "w", encoding="utf-16") as f:
            # Task Scheduler aceita UTF-16 com declaração correspondente.
            f.write(xml.replace("encoding='UTF-8'", "encoding='utf-16'").replace("encoding='utf-8'", "encoding='utf-16'"))
        _exigir(_rodar(["schtasks", "/Create", "/TN", nome, "/XML", caminho, "/F"]), "registrar tarefa")
    finally:
        os.unlink(caminho)
    print(f"{tarefa}: instalado a cada {minutos} min, enquanto o usuário estiver conectado.")
    return True
