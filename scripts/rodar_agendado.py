#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Leandro Garcia
# SPDX-License-Identifier: MIT
"""Entrada dos agendadores nativos. Sem shell e com log/resultado privados por tarefa."""
import argparse
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from whatsapp_local.config import Config


def executar(config, tarefa):
    cfg = Config(config)
    logs = Path(cfg.pasta_dados) / "logs"
    logs.mkdir(parents=True, exist_ok=True, mode=0o700)
    agora = lambda: datetime.datetime.now().astimezone().isoformat()
    estado = {"tarefa": tarefa, "iniciado_em": agora(), "codigo": None}

    def salvar():
        fd, tmp = tempfile.mkstemp(dir=logs, prefix=".agendamento-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(estado, f, ensure_ascii=False)
        os.replace(tmp, logs / (tarefa + "-resultado.json"))

    salvar()
    log = logs / (tarefa + "-agendado.log")
    if log.exists() and log.stat().st_size > 2 * 1024 * 1024:
        os.replace(log, log.with_suffix(".log.1"))
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write("\n== " + estado["iniciado_em"] + " " + tarefa + "\n")
        f.flush()
        try:
            r = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "wa"),
                                "--config", cfg.caminho, tarefa], stdout=f, stderr=f)
            estado["codigo"] = r.returncode
        except OSError as e:
            estado["codigo"] = 1
            f.write("Falha ao iniciar: " + type(e).__name__ + "\n")
        estado["terminado_em"] = agora()
        f.write("codigo=" + str(estado["codigo"]) + "\n")
    salvar()
    return estado["codigo"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", required=True)
    p.add_argument("--tarefa", choices=("coletar", "sync"), required=True)
    a = p.parse_args()
    raise SystemExit(executar(a.config, a.tarefa))
