# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The guarded way to a church website: host names only, public addresses only, https on port 443.

A person types the address, so this site must not reach its own network (SSRF), or a new address after
the check (DNS rebinding). requests has no such guard, and no limit for a whole call: a website that sends
a byte now and then would hold it for hours. So a call goes to the checked address with the TLS name check
of the host, with no redirect, and with a limit for its time and its size. It never writes an Integration
Request, which would keep the whole call.

The site config key eit_allow_local_church_sites (never developer_mode or allow_tests) also allows http,
a port and localhost names, for a check with two local sites.
"""

import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager, suppress
from urllib.parse import urlsplit

import certifi
import frappe
from frappe import _

from evangelizeit.church_sites import errors

MAX_HOST_LENGTH = 100
MAX_ANSWER = 256 * 1024
LABEL = re.compile(r"[a-z0-9-]+")
LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa", ".onion", ".test", ".invalid")
PORTS = {"https": 443, "http": 80}
# In seconds: to connect, and for the whole call.
CONNECT_LIMIT = 5
CALL_LIMIT = 20
# IPv6 forms that carry an IPv4 address in their last 32 bits: IPv4-compatible, IPv4-translated and NAT64.
IPV4_CARRIERS = tuple(map(ipaddress.IPv6Network, ("::/96", "::ffff:0:0:0/96", "64:ff9b::/96")))


def check_address(address: str) -> str:
	"""The host of a church website address that a person typed (host, https://host or https://host/).

	It gives the lower case IDNA host, with ":port" only for a local site, or a ValidationError.
	"""
	host = get_host(address or "", is_local_allowed())
	if not host:
		frappe.throw(_("We cannot find a church website at this address. Check the address and try again."))

	return host


def is_local_allowed() -> bool:
	return bool(frappe.conf.get("eit_allow_local_church_sites"))


def get_host(address: str, local: bool) -> str | None:
	"""The host of an address, or None for an address that a church website cannot have."""
	text = address.strip()
	try:
		parts = urlsplit(text if "://" in text else f"https://{text}")
		port = parts.port
	except ValueError:
		return None

	schemes = ("https", "http") if local else ("https",)
	if parts.scheme not in schemes:
		return None

	if parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/"):
		return None

	if port is not None and not local:
		return None

	host = get_name(parts.hostname or "", local)
	return f"{host}:{port}" if host and port is not None else host


def get_name(hostname: str, local: bool) -> str | None:
	"""The IDNA form of a host name, or None for an IP literal, a local name or a name that is not valid."""
	try:
		name = hostname.encode("idna").decode("ascii").lower()
	except UnicodeError:
		return None

	if not name or is_ip_address(name) or len(name) > MAX_HOST_LENGTH:
		return None

	labels = name.split(".")
	if not all(LABEL.fullmatch(label) for label in labels):
		return None

	if name == "localhost" or name.endswith(LOCAL_SUFFIXES):
		is_localhost = name == "localhost" or name.endswith(".localhost")
		return name if local and is_localhost else None

	# A top-level domain starts with a letter: "127.1" or "0x7f.0.0.1" is an IPv4 address for getaddrinfo.
	return name if len(labels) > 1 and labels[-1][0].isalpha() else None


def is_ip_address(name: str) -> bool:
	try:
		ipaddress.ip_address(name)
	except ValueError:
		return False

	return True


def get_url(host: str) -> str:
	"""The address of a church website: https, or http for a localhost name of the dev exception."""
	name = host.partition(":")[0]
	scheme = "http" if name == "localhost" or name.endswith(".localhost") else "https"
	return f"{scheme}://{host}"


def resolve(host: str) -> str:
	"""One checked address of a host, to pin the connection to. Every address of the name must be public.

	The dev exception also lets a loopback address pass. No answer, or an address that is not allowed,
	raises ChurchUnreachable with the code unreachable.
	"""
	parts = urlsplit(get_url(host))
	try:
		answers = socket.getaddrinfo(
			parts.hostname, parts.port or PORTS[parts.scheme], type=socket.SOCK_STREAM
		)
	except (OSError, UnicodeError) as error:
		raise errors.get_error("unreachable", host) from error

	local = is_local_allowed()
	addresses = [answer[4][0] for answer in answers]
	if not addresses or not all(is_allowed(address, local) for address in addresses):
		raise errors.get_error("unreachable", host)

	return addresses[0]


def is_allowed(address: str, local: bool) -> bool:
	try:
		ip = ipaddress.ip_address(address)
	except ValueError:
		return False

	return (local and ip.is_loopback) or is_public(ip)


def is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
	"""A global unicast address. An IPv6 address that carries an IPv4 address must carry a public one."""
	if not ip.is_global or ip.is_multicast:
		return False

	if ip.version == 4:
		return True

	# The old site-local range (fec0::/10) is private, but Python calls it global.
	if ip.is_site_local:
		return False

	carried = ip.ipv4_mapped
	if carried is None and any(ip in carrier for carrier in IPV4_CARRIERS):
		carried = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)

	return carried is None or is_public(carried)


def send(
	host: str, method: str, path: str, body: bytes = b"", headers: dict | None = None
) -> tuple[int, dict]:
	"""Send one call to a church website, pinned to an address that resolve checked.

	Returns the HTTP status and the JSON object of the answer ({} when the body is not a JSON object). Raises
	ChurchUnreachable: with the code unreachable for no answer, a call over its time, a DNS or TLS failure or an
	address that is not public, and with the code answer for a body over 256 KB. The caller logs.
	"""
	if get_host(host, is_local_allowed()) != host:
		raise errors.get_error("unreachable", host)

	address = resolve(host)
	try:
		with connect(host, address) as connection:
			connection.request(method, path, body or None, {**(headers or {}), "Host": host})
			with connection.getresponse() as response:
				data = response.read(MAX_ANSWER + 1)
	except (http.client.HTTPException, OSError) as error:
		raise errors.get_error("unreachable", host) from error

	if len(data) > MAX_ANSWER:
		raise errors.get_error("answer", host)

	return response.status, get_object(data)


@contextmanager
def connect(host: str, address: str) -> Generator[http.client.HTTPConnection, None, None]:
	"""A connection to the checked address, with the TLS name check of the host. It ends after CALL_LIMIT seconds,
	also in the middle of an answer: the timeout of a socket starts again with each byte.
	"""
	parts = urlsplit(get_url(host))
	is_https = parts.scheme == "https"
	ends_at = time.monotonic() + CALL_LIMIT
	sock = socket.create_connection((address, parts.port or PORTS[parts.scheme]), timeout=CONNECT_LIMIT)
	sock.settimeout(CALL_LIMIT)
	if is_https:
		context = ssl.create_default_context(cafile=certifi.where())
		sock = context.wrap_socket(sock, server_hostname=parts.hostname, do_handshake_on_connect=False)

	timer = threading.Timer(ends_at - time.monotonic(), wake, [sock])
	timer.start()
	try:
		if is_https:
			sock.do_handshake()

		connection = http.client.HTTPConnection(host)
		connection.sock = sock
		yield connection
	finally:
		timer.cancel()
		sock.close()

	if time.monotonic() >= ends_at:
		raise TimeoutError


def wake(sock: socket.socket) -> None:
	"""End what waits for a socket in another thread. SSLSocket.shutdown would go on without TLS."""
	with suppress(OSError):
		socket.socket.shutdown(sock, socket.SHUT_RDWR)


def get_object(data: bytes) -> dict:
	"""The JSON object of an answer body, or {} for anything else."""
	try:
		answer = json.loads(data)
	except (ValueError, RecursionError):
		return {}

	return answer if isinstance(answer, dict) else {}
