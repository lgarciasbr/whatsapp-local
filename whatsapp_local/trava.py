# SPDX-FileCopyrightText: 2026 Leandro Garcia
# SPDX-License-Identifier: MIT
"""Trava contra duas sincronizações ao mesmo tempo (agendada e manual)."""
import contextlib
import os


class Ocupado(Exception):
    pass


@contextlib.contextmanager
def trava(caminho):
    from .cache import pasta_privada
    pasta_privada(os.path.dirname(caminho))
    with open(caminho, "a+") as f:
        try:
            import fcntl
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Ocupado("Já existe uma sincronização em execução.")
        except ImportError:  # Windows: sempre o mesmo byte, inclusive em arquivo recém-criado.
            import msvcrt
            # Não leia o byte: outro processo pode tê-lo bloqueado com trava obrigatória.
            if os.fstat(f.fileno()).st_size == 0:
                f.write(" ")
                f.flush()
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise Ocupado("Já existe uma sincronização em execução.")
        yield
