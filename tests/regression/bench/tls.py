"""An HTTPS address for a gateway that only speaks HTTP.

The web interface offers the acoustic readout only over HTTPS - a browser gives a page the microphone
only then - and the gateway itself serves plain HTTP; installations put a reverse proxy in front of it.
TlsFront is that proxy for the test bench: it listens on a port of this computer only, takes the TLS
off and passes the bytes on unchanged, so requests and WebSockets work as they do without it. Its
certificate is made for this run, is valid for localhost only and never leaves the computer; the browser
of the test is told to accept it.
"""
import datetime
import os
import select
import socket
import ssl
import tempfile
import threading

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


def _certificate(directory):
    """A certificate for localhost and its key, as files in `directory`: (certificate path, key path)."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                   .serial_number(x509.random_serial_number())
                   .not_valid_before(now - datetime.timedelta(minutes=5))
                   .not_valid_after(now + datetime.timedelta(days=1))
                   .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
                   .sign(key, hashes.SHA256()))
    cert_path, key_path = os.path.join(directory, "cert.pem"), os.path.join(directory, "key.pem")
    with open(cert_path, "wb") as f:
        f.write(certificate.public_bytes(serialization.Encoding.PEM))
    with open(key_path, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
    return cert_path, key_path


def _relay(secure, upstream):
    """Pass the bytes on in both directions until one side closes. One thread per connection: a TLS
    socket is not made for a reader and a writer in two threads."""
    try:
        while True:
            # decrypted bytes may already wait inside the TLS layer, where select() does not see them
            readable = [secure] if secure.pending() else select.select([secure, upstream], [], [], 30)[0]
            for source in readable:
                data = source.recv(65536)
                if not data:
                    return
                (upstream if source is secure else secure).sendall(data)
    except (OSError, ValueError):
        pass
    finally:
        for s in (secure, upstream):
            try:
                s.close()
            except OSError:
                pass


class TlsFront:
    """`with TlsFront(host, port) as front:` - front.url is the HTTPS address of that host."""

    def __init__(self, host, port=80):
        self.target = (host, port)
        self._directory = tempfile.TemporaryDirectory(prefix="gg-tls-")
        self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._context.load_cert_chain(*_certificate(self._directory.name))
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.url = "https://localhost:%d" % self._listener.getsockname()[1]
        self._closed = False
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self._closed:
            try:
                client, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client):
        try:
            client.settimeout(20)
            secure = self._context.wrap_socket(client, server_side=True)
            secure.settimeout(None)
            upstream = socket.create_connection(self.target, timeout=20)
            upstream.settimeout(None)
        except OSError:  # a handshake that failed, a gateway that does not answer: the browser sees it
            client.close()
            return
        _relay(secure, upstream)

    def close(self):
        self._closed = True
        self._listener.close()
        self._directory.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
