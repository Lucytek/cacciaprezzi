"""Quale interfaccia mostrare: la copia compattata creata da tools/pubblica.js, oppure static/ se manca.

La copia sta in pubblicata/<impronta dei file di static/>: così il server non può mostrarne una di un'altra versione.
"""
import hashlib
import logging
from pathlib import Path

log = logging.getLogger("prezzi")


def fingerprint(project: Path):
    """Lo stesso calcolo di impronta() in tools/pubblica.js."""
    static, h = project / "static", hashlib.sha256()
    names = sorted(p.relative_to(static).as_posix() for p in static.rglob("*") if p.is_file())
    for name in names:
        h.update(name.encode() + b"\0" + (static / name).read_bytes())
    h.update((project / "tools" / "compatta.js").read_bytes())
    return h.hexdigest()[:16]


def folder(project: Path):
    copy = project / "pubblicata" / fingerprint(project)
    if copy.is_dir():
        return copy
    log.warning("manca la copia compattata dell'interfaccia: uso static/ (si crea con: npm run pubblica)")
    return project / "static"
