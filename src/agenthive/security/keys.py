"""Ed25519 key generation and loading.

Two independent key pairs (blueprint §9.2, §26):

* ``jwt_*``       — user access tokens (API signs and verifies).
* ``mcp_token_*`` — short-lived agent→MCP tokens (worker signs, MCP servers
  verify with the public key only, so a compromised MCP server cannot mint tokens).

Run ``agenthive-keys [--out secrets]`` once per environment.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

KEY_PAIRS = ("jwt", "mcp_token")


def generate_pair(
    out_dir: Path, name: str, *, overwrite: bool = False, owner: tuple[int, int] | None = None
) -> bool:
    priv_path = out_dir / f"{name}_private.pem"
    pub_path = out_dir / f"{name}_public.pem"
    if priv_path.exists() and not overwrite:
        return False
    key = Ed25519PrivateKey.generate()
    priv_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    pub_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    # Create the private key file with owner-only permissions from the start.
    fd = os.open(priv_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(priv_pem)
    pub_path.write_bytes(pub_pem)
    if owner is not None:  # e.g. so the non-root container user can read the key
        os.chown(priv_path, *owner)
        os.chown(pub_path, *owner)
    return True


def load_private_key(path: Path) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise TypeError(f"{path} is not an Ed25519 private key")
    return key


def load_public_key(path: Path) -> Ed25519PublicKey:
    key = serialization.load_pem_public_key(path.read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise TypeError(f"{path} is not an Ed25519 public key")
    return key


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate AgentHive signing keys")
    parser.add_argument("--out", type=Path, default=Path("secrets"))
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace existing keys (invalidates all issued tokens)",
    )
    parser.add_argument(
        "--owner",
        default=None,
        metavar="UID:GID",
        help="chown generated files (used by the Docker setup task)",
    )
    args = parser.parse_args(argv)
    owner = None
    if args.owner:
        uid, gid = (int(x) for x in args.owner.split(":"))
        owner = (uid, gid)
    for name in KEY_PAIRS:
        created = generate_pair(args.out, name, overwrite=args.overwrite, owner=owner)
        status = "created" if created else "exists (kept)"
        sys.stdout.write(f"{name}: {status} in {args.out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
