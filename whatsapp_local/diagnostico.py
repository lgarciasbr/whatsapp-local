# SPDX-FileCopyrightText: 2026 Leandro Garcia
# SPDX-License-Identifier: MIT
"""Conferência da instalação. Não expõe números, API keys ou conteúdo de mensagens."""
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess

from . import agendar, transcricao
from .config import abrir_fonte
from .modelo import ErroFonte


def conferir(cfg, conectar=False, tarefa=None, conta=None):
    if conta:
        cfg.conta(conta)
    nomes = [conta] if conta else list(cfg.contas)
    checks = []
    def check(nome, ok, detalhe=""):
        checks.append({"item": nome, "ok": bool(ok), "detalhe": detalhe})
    check("configuração", cfg.existe and bool(cfg.contas), "Contas precisam estar configuradas.")
    faltam = transcricao.faltando(cfg.whisper)
    check("dependências de transcrição", not faltam, ", ".join(faltam))
    try:
        transcricao.modelo(cfg.whisper)
        check("modelo de transcrição", True)
    except transcricao.SemModelo:
        check("modelo de transcrição", False, "Escolha um modelo com wa baixar-modelo.")
    for nome in nomes:
        try:
            fonte = abrir_fonte(cfg, nome)
            if fonte.tipo == "wacli":
                if not fonte.executavel:
                    raise ErroFonte("Comando wacli ausente.")
                cmd = [fonte.executavel, "--store", fonte.store, "--json", "doctor"]
                if conectar:
                    cmd.append("--connect")
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
                d = json.loads(r.stdout).get("data") or {}
                ok = r.returncode == 0 and d.get("authenticated") and not d.get("session_revoked")
                if conectar:
                    ok = ok and d.get("connected")
                check("conta " + nome, ok, "Sessão precisa estar pareada" + (" e conectada." if conectar else "."))
            elif fonte.tipo == "waha":
                status, _ = fonte.testar()
                check("conta " + nome, status == "WORKING", "Sessão " + str(status))
            else:
                fonte.conversas()
                check("conta " + nome, True)
        except (ErroFonte, OSError, ValueError, sqlite3.Error, subprocess.TimeoutExpired):
            check("conta " + nome, False, "Não foi possível validar a fonte. Confira instalação, acesso e pareamento.")
    if tarefa:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                registrado = agendar.agendar(cfg, 30, False, False, tarefa, status=True)
            check("agendamento " + tarefa, registrado)
        except ErroFonte as e:
            check("agendamento " + tarefa, False, str(e))
        p = Path(cfg.pasta_dados) / "logs" / (tarefa + "-resultado.json")
        try:
            with p.open(encoding="utf-8") as f:
                resultado = json.load(f)
            check("última execução " + tarefa, resultado.get("codigo") == 0,
                  "codigo=" + str(resultado.get("codigo")) + "; término=" + str(resultado.get("terminado_em")))
        except (OSError, ValueError):
            check("última execução " + tarefa, False, "Ainda não há execução confirmada no log.")
    return {"ok": all(c["ok"] for c in checks), "verificacoes": checks}
