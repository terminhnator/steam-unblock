import asyncio
import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import tempfile

import decky

HOSTS_PATH = "/etc/hosts"
BEGIN_MARKER = "# BEGIN steam-unblock"
END_MARKER = "# END steam-unblock"

DEFAULT_ENTRIES = [
    {"ip": "23.48.10.112", "host": "store.steampowered.com"},
    {"ip": "104.69.160.135", "host": "steamcommunity.com"},
]

HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))+$"
)

CA_BUNDLES = [
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/ca-certificates/extracted/tls-ca-bundle.pem",
]


def _settings_path() -> str:
    return os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json")


def _backup_path() -> str:
    return os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "hosts.original")


def validate_entry(ip: str, host: str) -> str | None:
    """Return an error message, or None if the entry is valid."""
    try:
        ipaddress.IPv4Address(ip.strip())
    except ValueError:
        return f"'{ip}' is not a valid IPv4 address"
    if not HOSTNAME_RE.match(host.strip()):
        return f"'{host}' is not a valid hostname"
    return None


def load_settings() -> dict:
    try:
        with open(_settings_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        entries = [
            {"ip": str(e["ip"]).strip(), "host": str(e["host"]).strip().lower()}
            for e in data.get("entries", [])
            if validate_entry(str(e.get("ip", "")), str(e.get("host", ""))) is None
        ]
        return {"enabled": bool(data.get("enabled", True)), "entries": entries}
    except FileNotFoundError:
        return {"enabled": True, "entries": [dict(e) for e in DEFAULT_ENTRIES]}
    except Exception as e:  # corrupt file: fall back to defaults
        decky.logger.error(f"Could not read settings, using defaults: {e}")
        return {"enabled": True, "entries": [dict(e) for e in DEFAULT_ENTRIES]}


def save_settings(settings: dict) -> None:
    os.makedirs(decky.DECKY_PLUGIN_SETTINGS_DIR, exist_ok=True)
    tmp = _settings_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)
    os.replace(tmp, _settings_path())


def read_hosts() -> str:
    try:
        with open(HOSTS_PATH, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def strip_block(text: str) -> str:
    """Remove our managed block (and only it) from the hosts text."""
    out = []
    inside = False
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped == BEGIN_MARKER:
            inside = True
            continue
        if stripped == END_MARKER:
            inside = False
            continue
        if not inside:
            out.append(line)
    return "".join(out)


def build_block(entries: list) -> str:
    lines = [BEGIN_MARKER + "\n"]
    lines += [f"{e['ip']} {e['host']}\n" for e in entries]
    lines.append(END_MARKER + "\n")
    return "".join(lines)


def write_hosts(text: str) -> None:
    """Atomically replace /etc/hosts, keeping its permissions."""
    st = os.stat(HOSTS_PATH) if os.path.exists(HOSTS_PATH) else None
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(HOSTS_PATH), prefix=".hosts.steam-unblock.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, st.st_mode & 0o7777 if st else 0o644)
        if st:
            os.chown(tmp, st.st_uid, st.st_gid)
        os.replace(tmp, HOSTS_PATH)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def backup_once() -> None:
    if os.path.exists(HOSTS_PATH) and not os.path.exists(_backup_path()):
        os.makedirs(decky.DECKY_PLUGIN_SETTINGS_DIR, exist_ok=True)
        shutil.copy2(HOSTS_PATH, _backup_path())
        decky.logger.info(f"Backed up original hosts file to {_backup_path()}")


def apply_hosts(settings: dict) -> None:
    """Make /etc/hosts match the settings: block present if enabled, absent otherwise.

    The block goes at the TOP of the file: the resolver uses the first matching
    line, so this makes our entries win over any older lines for the same hosts.
    """
    current = read_hosts()
    base = strip_block(current)
    if settings["enabled"] and settings["entries"]:
        new = build_block(settings["entries"]) + base
    else:
        new = base
    if new != current:
        backup_once()
        write_hosts(new)
        decky.logger.info("Updated /etc/hosts")


def block_matches(settings: dict) -> bool:
    current = read_hosts()
    has_block = BEGIN_MARKER in current
    if not (settings["enabled"] and settings["entries"]):
        return not has_block
    return current.startswith(build_block(settings["entries"]))


def find_conflicts(settings: dict) -> list:
    """Lines outside our block that also map one of our hostnames."""
    managed = {e["host"] for e in settings["entries"]}
    conflicts = []
    for line in strip_block(read_hosts()).splitlines():
        fields = line.split("#", 1)[0].split()
        if len(fields) >= 2 and managed & {h.lower() for h in fields[1:]}:
            conflicts.append(line.strip())
    return conflicts


def _ssl_context() -> ssl.SSLContext:
    for path in CA_BUNDLES:
        if os.path.exists(path):
            return ssl.create_default_context(cafile=path)
    return ssl.create_default_context()


def test_one(ip: str, host: str, timeout: float = 6.0) -> dict:
    """Connect to ip:443 using host as the TLS name, verify the certificate, send HEAD /."""
    try:
        ctx = _ssl_context()
        with socket.create_connection((ip, 443), timeout=timeout) as raw:
            with ctx.wrap_socket(raw, server_hostname=host) as tls:
                tls.settimeout(timeout)
                tls.sendall(
                    f"HEAD / HTTP/1.1\r\nHost: {host}\r\nUser-Agent: steam-unblock\r\n"
                    "Connection: close\r\n\r\n".encode()
                )
                status = tls.recv(256).split(b"\r\n", 1)[0].decode(errors="replace")
        if status.startswith("HTTP/"):
            return {"ip": ip, "host": host, "ok": True, "detail": status}
        return {"ip": ip, "host": host, "ok": False, "detail": f"Unexpected reply: {status!r}"}
    except ssl.SSLCertVerificationError as e:
        return {"ip": ip, "host": host, "ok": False, "detail": f"Certificate error: {e.verify_message}"}
    except Exception as e:
        return {"ip": ip, "host": host, "ok": False, "detail": f"{type(e).__name__}: {e}"}


class Plugin:
    async def get_state(self) -> dict:
        settings = load_settings()
        return {
            **settings,
            "applied": block_matches(settings),
            "conflicts": find_conflicts(settings),
        }

    async def set_enabled(self, enabled: bool) -> dict:
        settings = load_settings()
        settings["enabled"] = bool(enabled)
        save_settings(settings)
        apply_hosts(settings)
        return await self.get_state()

    async def set_entries(self, entries: list) -> dict:
        """Replace the entry list. Raises (rejecting the frontend promise) on invalid input."""
        clean = []
        for e in entries:
            ip, host = str(e.get("ip", "")).strip(), str(e.get("host", "")).strip().lower()
            err = validate_entry(ip, host)
            if err:
                raise ValueError(err)
            clean.append({"ip": ip, "host": host})
        settings = load_settings()
        settings["entries"] = clean
        save_settings(settings)
        apply_hosts(settings)
        return await self.get_state()

    async def test_entries(self) -> list:
        settings = load_settings()
        return await asyncio.gather(
            *(asyncio.to_thread(test_one, e["ip"], e["host"]) for e in settings["entries"])
        )

    async def _main(self):
        # Runs every time Decky loads the plugin, i.e. on every boot.
        try:
            settings = load_settings()
            if not os.path.exists(_settings_path()):
                save_settings(settings)  # first install: persist defaults (enabled)
            apply_hosts(settings)
            decky.logger.info(f"Applied on startup (enabled={settings['enabled']})")
        except Exception as e:
            decky.logger.error(f"Failed to apply hosts on startup: {e}")

    async def _unload(self):
        pass

    async def _uninstall(self):
        try:
            current = read_hosts()
            stripped = strip_block(current)
            if stripped != current:
                write_hosts(stripped)
            decky.logger.info("Removed steam-unblock block from /etc/hosts")
        except Exception as e:
            decky.logger.error(f"Failed to clean /etc/hosts on uninstall: {e}")
