#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Leandro Garcia
# SPDX-License-Identifier: MIT
"""Instalador guiado do whatsapp-local (macOS, Linux e Windows, candidato a testes).

    python3 instalar.py

Confere as dependências, cria o comando `wa`, configura contas (wacli, app do Mac ou WAHA)
e instala a skill para os agentes (Claude Code, Pi, Codex). Pode rodar de novo: o que já
existe é mantido, a menos que você peça para trocar.
"""
import getpass
import json
import os
import shutil
import subprocess
import sys

AQUI = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, AQUI)

from whatsapp_local.config import Config, DADOS_PADRAO, PASTA_CONFIG, nome_variavel  # noqa: E402
from whatsapp_local.modelo import ErroFonte

AGENTES = {"Claude Code": "~/.claude/skills", "Pi": "~/.pi/agent/skills", "Codex": "~/.codex/skills"}


def perguntar(texto, padrao=""):
    r = input(f"{texto}" + (f" [{padrao}]" if padrao else "") + ": ").strip()
    return r or padrao


def sim(texto, padrao=True):
    r = input(f"{texto} [{'S/n' if padrao else 's/N'}]: ").strip().lower()
    return padrao if not r else r.startswith("s") or r.startswith("y")


def titulo(t):
    print(f"\n== {t} ==")


def dependencias():
    titulo("Dependências")
    if sys.version_info < (3, 9):
        sys.exit("Precisa do Python 3.9 ou mais novo.")
    if sys.platform == "win32":
        print("Windows: candidato a testes. Não use WSL para instalar a tarefa nativa do Windows.")
    from whatsapp_local.transcricao import faltando
    falta = faltando(Config().whisper)
    if not falta:
        print("ffmpeg e whisper-cli: ok")
        return
    print("Falta: " + ", ".join(falta) + " (necessários para transcrever).")
    if sys.platform == "darwin":
        print("  brew install ffmpeg whisper-cpp")
    elif sys.platform == "win32":
        print("  ffmpeg: winget install --exact --id Gyan.FFmpeg")
        print("  whisper-cli: siga INSTALACAO-IA.md (build nativo com CMake e compilador C++).")
        print("  Confira ffmpeg, ffprobe e whisper-cli.exe no PATH antes de agendar.")
    else:
        print("  ffmpeg: sudo apt install ffmpeg (ou o gerenciador da sua distribuição)")
        print("  whisper-cli: compile o whisper.cpp (https://github.com/ggml-org/whisper.cpp):")
        print("    git clone https://github.com/ggml-org/whisper.cpp && cd whisper.cpp")
        print("    cmake -B build && cmake --build build -j --config Release")
        print("    e ponha build/bin/whisper-cli no PATH, ou aponte em \"whisper\": {\"executavel\": ...}")
    print("É possível configurar agora, mas a instalação só estará pronta depois da conferência final.")


def comando():
    titulo("Comando wa")
    pasta = os.path.expanduser("~/.local/bin")
    destino = os.path.join(pasta, "wa.cmd" if sys.platform == "win32" else "wa")
    origem = os.path.join(AQUI, "wa")
    if sys.platform == "win32":
        os.makedirs(pasta, exist_ok=True)
        q = lambda s: s.replace("%", "%%")
        conteudo = '@echo off\nchcp 65001 >nul\nsetlocal DisableDelayedExpansion\nset PYTHONUTF8=1\n"' + q(sys.executable) + '" "' + q(origem) + '" %*\n'
        if os.path.exists(destino):
            with open(destino, encoding="utf-8") as f:
                atual = f.read()
            if atual != conteudo:
                print(f"{destino} já existe com outro comando; não sobrescrevi.")
                return
        else:
            with open(destino, "w", encoding="utf-8") as f:
                f.write(conteudo)
        print(f"Comando criado: {destino}. Até configurar o PATH, use python \"{origem}\".")
    elif os.path.islink(destino) and os.path.realpath(destino) == os.path.realpath(origem):
        print(f"{destino}: ok")
    elif os.path.exists(destino) or os.path.islink(destino):
        print(f"{destino} já existe e aponta para outro lugar; não mexi. Remova se quiser trocar.")
    else:
        os.makedirs(pasta, exist_ok=True)
        os.symlink(origem, destino)
        print(f"Criado: {destino} -> {origem}")
    if pasta not in os.environ.get("PATH", "").split(os.pathsep):
        print(f"Aviso: {pasta} não está no PATH. Adicione essa pasta ao PATH do seu usuário e reabra o terminal.")


def configurar():
    titulo("Configuração")
    caminho = os.environ.get("WA_CONFIG") or os.path.join(PASTA_CONFIG, "config.json")
    if os.path.exists(caminho) and not sim(f"{caminho} já existe. Refazer?", False):
        return
    os.makedirs(os.path.dirname(caminho), mode=0o700, exist_ok=True)
    dados = perguntar("Pasta dos dados (mídia baixada e transcrições)", DADOS_PADRAO)
    contas, segredos = {}, {}
    if sys.platform == "darwin" and sim("Ler o WhatsApp Desktop deste Mac?", False):
        contas[perguntar("Nome da conta", "mac")] = {"fonte": "desktop"}
    while sim("Adicionar um servidor WAHA?", False):
        nome = perguntar("Nome da conta (ex.: trabalho)", "waha")
        url = perguntar("URL do WAHA (ex.: https://waha.exemplo.com)")
        sessao = perguntar("Sessão", "default")
        chave = getpass.getpass("API key do WAHA (não aparece ao digitar): ").strip()
        contas[nome] = {"fonte": "waha", "url": url.rstrip("/"), "sessao": sessao}
        if chave:
            segredos[nome_variavel(nome)] = chave
    while sim("Adicionar uma conta lida pelo wacli (sem servidor)?", not contas):
        nome = perguntar("Nome da conta", "wacli")
        item = {"fonte": "wacli"}
        conta_wacli = perguntar("Nome da conta no wacli (vazio usa a padrão)", "")
        store = perguntar("Pasta do espelho (vazio usa o config do wacli)", "")
        if conta_wacli:
            item["conta_wacli"] = conta_wacli
        if store:
            item["store"] = store
        contas[nome] = item
        print("O wa não pareia. Neste computador, uma vez:")
        print("  Instale o wacli para seu sistema (veja INSTALACAO-IA.md).")
        print(f"  wacli accounts add {conta_wacli or nome}" if conta_wacli else "  wacli auth (conta padrão)")
        print("Depois o wa sync atualiza o espelho sozinho. Não use o wacli para enviar mensagem.")
    if not contas:
        print("Nenhuma conta configurada; rode de novo quando quiser.")
        return
    config = {"dados": dados, "conta_padrao": next(iter(contas)), "contas": contas,
              "whisper": {"idioma": perguntar("Idioma das transcrições (pt, en, auto...)", "pt")}}
    if not shutil.which("whisper-cli"):
        executavel = perguntar("Caminho do whisper-cli já instalado (vazio para configurar depois)")
        if executavel:
            config["whisper"]["executavel"] = os.path.expanduser(executavel)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
    os.chmod(caminho, 0o600)
    print(f"Gravado: {caminho}")
    if segredos:
        arquivo = os.path.join(os.path.dirname(caminho), "segredos.env")
        antigos = {}
        if os.path.exists(arquivo):
            with open(arquivo, encoding="utf-8") as f:
                antigos = dict(l.strip().split("=", 1) for l in f if "=" in l and not l.startswith("#"))
        antigos.update(segredos)
        fd = os.open(arquivo, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("".join(f"{k}={v}\n" for k, v in antigos.items()))
        print(f"API keys em {arquivo} (só o seu usuário lê).")


def skill():
    titulo("Skill para agentes")
    origem = os.path.join(AQUI, "skill", "SKILL.md")
    for agente, pasta in AGENTES.items():
        pasta = os.path.expanduser(pasta)
        if not os.path.isdir(os.path.dirname(pasta)):
            continue  # agente não instalado
        destino = os.path.join(pasta, "whatsapp-local", "SKILL.md")
        if os.path.islink(destino) and os.path.realpath(destino) == os.path.realpath(origem):
            print(f"{agente}: ok")
            continue
        if os.path.exists(destino) or not sim(f"Instalar a skill no {agente} ({pasta})?"):
            print(f"{agente}: não mexi" + (f" ({destino} já existe)" if os.path.exists(destino) else ""))
            continue
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        if sys.platform == "win32":
            shutil.copyfile(origem, destino)  # sem exigir privilégios para criar symlink
        else:
            os.symlink(origem, destino)
        print(f"{agente}: {destino}")


def conferir():
    titulo("Conferência e agendamento")
    from whatsapp_local.config import Config
    from whatsapp_local.diagnostico import conferir as diagnostico
    from whatsapp_local.agendar import agendar
    cfg = Config()
    r = diagnostico(cfg, conectar=True)
    for c in r["verificacoes"]:
        print(("OK" if c["ok"] else "PENDENTE") + " · " + c["item"] +
              (": " + c["detalhe"] if c["detalhe"] else ""))
    if not r["ok"]:
        print("Instalação incompleta. Resolva as pendências e execute o instalador novamente. Nada foi agendado.")
        return False
    if any(c.get("fonte") == "wacli" for c in cfg.contas.values()):
        if sim("Ativar coleta nativa a cada 30 minutos, sem transcrever nem exportar?", False):
            agendar(cfg, 30, True, False, tarefa="coletar")
            print("Aguarde a primeira rodada e confira: wa diagnostico --conectar --agendamento coletar")
    if cfg.sync.get("conversas") and sim("Agendar também o sync completo das conversas escolhidas?", False):
        agendar(cfg, 30, True, False, tarefa="sync")
    print("Para pedir um transcript à IA, informe conversa, período e pasta de destino.")
    print("Um agendamento registrado ainda precisa de uma execução real confirmada no diagnóstico.")
    return True


if __name__ == "__main__":
    try:
        dependencias()
        comando()
        configurar()
        skill()
        raise SystemExit(0 if conferir() else 1)
    except (ErroFonte, OSError) as e:
        print(f"Instalação incompleta: {e}")
        raise SystemExit(1)
    except (KeyboardInterrupt, EOFError):
        print("\nInterrompido.")
        raise SystemExit(1)
