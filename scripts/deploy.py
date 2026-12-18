"""Publica archivos versionados de api/ en la raíz de la cuenta FTPS aislada."""

import io
import os
import re
import ssl
import subprocess
from ftplib import FTP_TLS
from pathlib import Path


def package():
    paths = subprocess.check_output(["git", "ls-files", "-z", "--", "api/"])
    files = {}
    for name in paths.decode().split("\0"):
        if not name:
            continue
        path = Path(name)
        relative = path.relative_to("api")
        if (path.is_symlink() or not path.resolve().is_relative_to(Path("api").resolve())
                or any(part.startswith(".") for part in relative.parts)
                or relative.parts[0] in {"public", "tmp", "__pycache__"}
                or path.suffix not in {".py", ".json", ".html", ".css", ".js", ".svg"}):
            raise ValueError(f"Revisar archivo antes de publicar: {name}")
        files[relative.as_posix()] = path.read_bytes()
    if "passenger_wsgi.py" not in files:
        raise ValueError("Falta el punto de entrada WSGI")
    return files


def pending(ftp, root, files):
    def read(name):
        buf = io.BytesIO()
        ftp.retrbinary("RETR " + name, buf.write)
        return buf.getvalue().replace(b"\r\n", b"\n")

    base = read("deploy-revision.txt").decode("ascii").strip()
    if not re.fullmatch("[a-f0-9]{40}", base):
        raise RuntimeError("Revisión remota desconocida")
    subprocess.run(["git", "merge-base", "--is-ancestor", base, "HEAD"], check=True)
    changed = {}
    for name, content in files.items():
        previous = subprocess.run(["git", "show", f"{base}:api/{name}"],
                                  capture_output=True)
        if name in root:
            current = read(name)
            if current == content.replace(b"\r\n", b"\n"):
                continue
            if previous.returncode or current != previous.stdout.replace(b"\r\n", b"\n"):
                raise RuntimeError(f"Cambio remoto sin integrar en {name}")
        elif previous.returncode == 0 or "/" in name:
            raise RuntimeError(f"Revisar ruta remota de {name}")
        changed[name] = content
    return changed


def deploy():
    files = package()
    sha = os.environ["GITHUB_SHA"]
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Revisión inválida")
    files["deploy-revision.txt"] = sha.encode("ascii")
    with FTP_TLS(context=ssl.create_default_context(), timeout=30) as ftp:
        ftp.connect(os.environ["FTPS_HOST"])
        ftp.login(os.environ["FTPS_USER"], os.environ["FTPS_PASSWORD"])
        ftp.prot_p()
        root = set(ftp.nlst())
        if "sii_api_app" in root and "public_html" in root:
            ftp.cwd("sii_api_app")
            root = set(ftp.nlst())
        if not {"tmp", "passenger_wsgi.py"} <= root or "public_html" in root:
            raise RuntimeError("La raíz FTPS no corresponde a la aplicación")
        revision = files.pop("deploy-revision.txt")
        files = pending(ftp, root, files)
        files["deploy-revision.txt"] = revision
        for name, content in files.items():
            for directory in reversed(Path(name).parents):
                if directory == Path("."):
                    continue
                if directory.name not in {Path(p).name for p in ftp.nlst(directory.parent.as_posix())}:
                    ftp.mkd(directory.as_posix())
            temp = f"{name}.{sha}.tmp"
            ftp.storbinary(f"STOR {temp}", io.BytesIO(content))
            if ftp.size(temp) != len(content):
                raise RuntimeError(f"Tamaño inesperado al subir {name}")
        for name in files:
            ftp.rename(f"{name}.{sha}.tmp", name)
            print(f"Publicado {name}")
        ftp.storbinary("STOR tmp/restart.txt", io.BytesIO(sha.encode("ascii")))


if __name__ == "__main__":
    deploy()
