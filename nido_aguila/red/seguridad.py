"""Cifrado y emparejamiento entre las dos PC (sin Qt).

- La principal crea una vez su certificado (clave EC P-256, válido 20 años) en su carpeta de datos, subcarpeta
  `red`. La conexión es TLS; la segunda PC no confía en ninguna autoridad: compara la huella SHA-256 del
  certificado con la que guardó al emparejarse.
- Emparejar: un administrador genera en la principal un código de 12 caracteres (vale 10 minutos y 5 intentos).
  En la segunda PC se escribe la IP y el código. Las dos partes prueban que lo conocen con HMAC del código sobre la
  huella del certificado que ven: si alguien se pusiera en medio con otro certificado, las huellas no coinciden y
  el emparejamiento falla. El código no viaja.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import ssl
from datetime import datetime, timedelta, timezone
from pathlib import Path

ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"          # sin 0/O ni 1/I, que se confunden al leerlos
LARGO_CODIGO = 12
MINUTOS_CODIGO = 10
INTENTOS_CODIGO = 5


def nuevo_codigo() -> str:
    c = "".join(secrets.choice(ALFABETO) for _ in range(LARGO_CODIGO))
    return "-".join(c[i:i + 4] for i in range(0, LARGO_CODIGO, 4))


def normalizar_codigo(texto: str) -> str:
    """Como lo escriban: con o sin guiones o espacios, en minúsculas o mayúsculas."""
    return re.sub(r"[^A-Za-z0-9]", "", texto).upper()


def prueba(codigo: str, quien: str, huella: str, nonce: str) -> str:
    """HMAC-SHA256 del código sobre quién habla, la huella del certificado y un número al azar."""
    return hmac.new(normalizar_codigo(codigo).encode(), f"{quien}|{huella}|{nonce}".encode(), hashlib.sha256).hexdigest()


def huella_der(der: bytes) -> str:
    return hashlib.sha256(der).hexdigest()


def huella_texto(huella: str) -> str:
    """Para mostrarla: 8 grupos de 4 (los primeros 32 caracteres bastan para compararla a ojo)."""
    return " ".join(huella[i:i + 4].upper() for i in range(0, 32, 4))


def certificado(carpeta: Path) -> tuple[Path, Path, str]:
    """El certificado de la principal (lo crea la primera vez). Regresa (certificado, clave, huella)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    crt, key = carpeta / "principal.crt", carpeta / "principal.key"
    if not (crt.is_file() and key.is_file()):
        carpeta.mkdir(parents=True, exist_ok=True)
        clave = ec.generate_private_key(ec.SECP256R1())
        nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Nido Águila — computadora principal")])
        desde = datetime.now(timezone.utc) - timedelta(days=1)
        cert = (x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre).public_key(clave.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(desde)
                .not_valid_after(desde + timedelta(days=365 * 20)).sign(clave, hashes.SHA256()))
        key.write_bytes(clave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                            serialization.NoEncryption()))
        crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    der = ssl.PEM_cert_to_DER_cert(crt.read_text(encoding="ascii"))
    return crt, key, huella_der(der)


def contexto_servidor(crt: Path, key: Path) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(crt, key)
    return ctx


def contexto_cliente() -> ssl.SSLContext:
    """Sin autoridades: la identidad de la principal se revisa con la huella guardada (`revisar_huella`)."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def huella_de_conexion(sock: ssl.SSLSocket) -> str:
    der = sock.getpeercert(binary_form=True)
    if not der:
        raise ssl.SSLError("La otra computadora no mandó su certificado")
    return huella_der(der)
