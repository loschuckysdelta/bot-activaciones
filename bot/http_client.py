"""Conexiones HTTP reutilizables por hilo, sin reintentar escrituras."""
from threading import local

import requests


_worker = local()


def session():
    client = getattr(_worker, "client", None)
    if client is None:
        client = _worker.client = requests.Session()
    return client
