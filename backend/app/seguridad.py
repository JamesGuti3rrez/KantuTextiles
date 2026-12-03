"""Clave de acceso, límites por IP e identificador de propietario (extraído de main.py sin cambiar la lógica).

Importante: CORS no es autenticación. La clave compartida y el identificador del navegador son
protecciones mínimas para uso local o de demostración; antes de abrir el servicio al público hace
falta autenticación real por usuario (ver docs/INTEGRACION_MODELO.md).
"""
from __future__ import annotations

import hashlib
import re
import secrets
import threading
import time
from collections import deque

from fastapi import HTTPException, Request

PROXIES_LOCALES = {"127.0.0.1", "::1"}
MAX_CLAVES_FALLIDAS = 10      # intentos con clave incorrecta…
VENTANA_CLAVES = 600          # …por IP cada 10 minutos
USUARIO_VALIDO = re.compile(r"^[A-Za-z0-9-]{16,64}$")


class VentanaPorIp:
    """Cuenta eventos por dirección IP dentro de una ventana deslizante de 'segundos'."""

    def __init__(self, maximo: int, segundos: float):
        self.maximo = maximo
        self.segundos = segundos
        self._marcas: dict[str, deque] = {}
        self._lock = threading.Lock()

    def _vigentes(self, cliente: str, ahora: float) -> deque | None:
        marcas = self._marcas.get(cliente)
        if marcas is None:
            return None
        while marcas and ahora - marcas[0] > self.segundos:
            marcas.popleft()
        if not marcas:
            del self._marcas[cliente]  # no acumular IPs que ya no se usan
            return None
        return marcas

    def lleno(self, cliente: str) -> bool:
        with self._lock:
            marcas = self._vigentes(cliente, time.monotonic())
            return marcas is not None and len(marcas) >= self.maximo

    def registrar(self, cliente: str) -> None:
        with self._lock:
            ahora = time.monotonic()
            self._vigentes(cliente, ahora)
            self._marcas.setdefault(cliente, deque()).append(ahora)

    def permitir(self, cliente: str) -> bool:
        """Registra el evento si hay cupo; devuelve False si ya se alcanzó el máximo."""
        with self._lock:
            ahora = time.monotonic()
            marcas = self._vigentes(cliente, ahora)
            if marcas is not None and len(marcas) >= self.maximo:
                return False
            self._marcas.setdefault(cliente, deque()).append(ahora)
            return True


def ip_cliente(request: Request) -> str:
    directa = request.client.host if request.client else "desconocido"
    # Solo se confía en el encabezado de Cloudflare si la conexión viene del propio equipo
    # (un proxy en la misma máquina); si no, cualquiera podría falsificarlo.
    if directa in PROXIES_LOCALES:
        return request.headers.get("cf-connecting-ip") or directa
    return directa


class Seguridad:
    def __init__(self, ajustes):
        self.ajustes = ajustes
        self.limite = VentanaPorIp(ajustes.max_por_minuto, 60)
        self.claves_fallidas = VentanaPorIp(MAX_CLAVES_FALLIDAS, VENTANA_CLAVES)

    def exigir_clave(self, request: Request) -> None:
        if not self.ajustes.clave:
            return
        ip = ip_cliente(request)
        if self.claves_fallidas.lleno(ip):
            raise HTTPException(status_code=429, detail="Demasiados intentos con una clave incorrecta. Espera unos minutos.")
        if not secrets.compare_digest(request.headers.get("x-kantu-clave", ""), self.ajustes.clave):
            self.claves_fallidas.registrar(ip)
            raise HTTPException(status_code=401, detail="Se necesita la clave de acceso.")

    def contar_solicitud(self, request: Request) -> None:
        if not self.limite.permitir(ip_cliente(request)):
            raise HTTPException(status_code=429, detail="Demasiadas solicitudes seguidas. Espera un momento.")

    def propietario(self, request: Request) -> str | None:
        """Hash del identificador aleatorio del navegador (cabecera X-Kantu-Usuario); nunca se guarda en claro."""
        valor = request.headers.get("x-kantu-usuario", "")
        if not valor:
            if self.ajustes.entorno == "produccion":
                raise HTTPException(status_code=400, detail="Falta el identificador del navegador.")
            return None
        if not USUARIO_VALIDO.match(valor):
            raise HTTPException(status_code=400, detail="Identificador del navegador no válido.")
        return hashlib.sha256(valor.encode("ascii")).hexdigest()
