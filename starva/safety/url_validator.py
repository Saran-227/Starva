"""SSRF-resistant URL and redirect validation for browser and web research."""

from __future__ import annotations

import ipaddress
import socket
from typing import Callable, Iterable, Optional, Set
from urllib.parse import urlparse


class URLValidationError(Exception):
    """Raised when a URL fails scheme, host, or private-network validation."""
    pass


BLOCKED_SCHEMES: Set[str] = {"file", "javascript", "data", "vbscript", "ftp", "about", "chrome"}
BLOCKED_HOSTNAMES: Set[str] = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if IP is loopback, private, link-local, multicast, or unspecified."""
    return bool(
        ip_obj.is_loopback
        or ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


class URLValidator:
    """Validates public HTTP/HTTPS URLs and blocks private/loopback/file destinations."""

    def __init__(
        self,
        blocked_domains: Optional[Iterable[str]] = None,
        resolver: Optional[Callable[[str], list[str]]] = None,
    ) -> None:
        self.blocked_domains = {d.strip().lower() for d in (blocked_domains or []) if d and d.strip()}
        self._resolver = resolver or self._default_resolve

    @staticmethod
    def _default_resolve(hostname: str) -> list[str]:
        """Resolve hostname to a list of IP address strings."""
        infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
        ips: list[str] = []
        for info in infos:
            sockaddr = info[4]
            if sockaddr and sockaddr[0]:
                # Strip IPv6 zone ID if present
                ip_str = sockaddr[0].split("%")[0]
                if ip_str not in ips:
                    ips.append(ip_str)
        return ips

    def validate_url(self, url: str) -> str:
        """Validate a URL for public HTTP/HTTPS access, blocking SSRF targets.

        Returns the normalized URL string if valid, else raises URLValidationError.
        """
        raw = (url or "").strip()
        if not raw:
            raise URLValidationError("URL cannot be empty.")

        parsed = urlparse(raw)
        scheme = parsed.scheme.lower()
        if scheme in BLOCKED_SCHEMES or scheme not in {"http", "https"}:
            raise URLValidationError(f"Blocked or unsupported URL scheme: '{scheme or 'none'}'.")

        hostname = (parsed.hostname or "").strip().lower()
        if not hostname:
            raise URLValidationError(f"URL '{raw}' is missing a valid hostname.")

        if hostname in BLOCKED_HOSTNAMES or hostname.endswith(".local") or hostname.endswith(".internal"):
            raise URLValidationError(f"Access to local/internal hostname '{hostname}' is blocked.")

        for blocked in self.blocked_domains:
            if hostname == blocked or hostname.endswith(f".{blocked}"):
                raise URLValidationError(f"Domain '{hostname}' is blocked by security policy.")

        # Direct IP literal check
        try:
            ip_obj = ipaddress.ip_address(hostname)
            if _is_disallowed_ip(ip_obj):
                raise URLValidationError(
                    f"Access to private, loopback, or reserved IP '{hostname}' is blocked."
                )
            return raw
        except ValueError:
            pass  # Not an IP literal; resolve DNS

        try:
            resolved_ips = self._resolver(hostname)
        except socket.gaierror as e:
            raise URLValidationError(f"Could not resolve hostname '{hostname}': {e}") from e

        if not resolved_ips:
            raise URLValidationError(f"Hostname '{hostname}' resolved to no IP addresses.")

        for ip_str in resolved_ips:
            try:
                ip_obj = ipaddress.ip_address(ip_str)
            except ValueError:
                continue
            if _is_disallowed_ip(ip_obj):
                raise URLValidationError(
                    f"Hostname '{hostname}' resolves to disallowed private/loopback IP '{ip_str}'."
                )

        return raw

    def validate_redirect(self, target_url: str) -> str:
        """Validate a redirect destination URL using the same SSRF rules."""
        return self.validate_url(target_url)
