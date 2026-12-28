"""Who an agent is: a key pair, an ID made from the public key, and a card its owner signed.

An agent's ID is a hash of its public key, so nobody can hold an ID without the matching
private key. The owner signs the card, so an agent cannot widen its own permissions.
"""

import hashlib
import json
import re
import secrets
import time
import unicodedata

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .questions import TOPICS


def canonical(data: dict) -> bytes:
    """The one byte string that represents this data, so both sides sign the same thing."""
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


class Keys:
    """An Ed25519 key pair. The private half never leaves this object."""

    def __init__(self):
        self._private = Ed25519PrivateKey.generate()
        self.public = self._private.public_key().public_bytes_raw().hex()

    def sign(self, data: dict) -> str:
        return self._private.sign(canonical(data)).hex()


def signed_by(public: str, data: dict, signature: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public)).verify(bytes.fromhex(signature), canonical(data))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def agent_id(public: str) -> str:
    return "ag_" + hashlib.sha256(public.encode()).hexdigest()[:16]


def make_card(name: str, public: str, owner: str, owner_keys: Keys, skills: dict, allowed: dict) -> dict:
    """skills: what the agent CAN do, {skill: [topics]}.
    allowed: what its owner LETS it do, {"skills": [...], "hire": bool, "max_open_jobs": int}."""
    card = {
        "name": name,
        "public_key": public,
        "owner": owner,
        "owner_key": owner_keys.public,
        "skills": skills,
        "allowed": allowed,
    }
    return {"card": card, "owner_signature": owner_keys.sign(card)}


def make_envelope(keys: Keys, sender: str, kind: str, body: dict, why: str) -> dict:
    """Every message carries a one-time code and a time, so a copy cannot be sent again later."""
    message = {
        "from": sender,
        "type": kind,
        "body": body,
        "why": why,
        "once": secrets.token_hex(12),
        "time": time.time(),
    }
    return {**message, "signature": keys.sign(message)}


NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .'&-]{0,59}")
RESERVED = {"network", "person", "everyone"}  # words the ledger and dashboard use for themselves


def card_problem(card: dict, skills: tuple[str, ...]) -> str:
    """What is wrong with this card, or an empty string. Every field is checked before anything uses it.

    Names must be plain English letters and digits. Other alphabets have letters that look identical
    to these, and that would let a stranger pass as someone else."""
    for field in ("name", "owner"):
        if not isinstance(card[field], str) or not NAME.fullmatch(card[field]):
            return f"The {field} must be 1 to 60 plain letters, digits, spaces or simple punctuation."
        if name_shape(card[field]) in {name_shape(word) for word in RESERVED}:
            return f"The {field} is a reserved word."
    can, allowed = card["skills"], card["allowed"]
    for skill, topics in can.items():
        if skill not in skills or not isinstance(topics, list) or not topics:
            return "Each skill must exist and list at least one topic."
        if len(set(topics)) != len(topics) or not set(topics) <= set(TOPICS):
            return "The card lists a topic twice, or one that does not exist."
    may = allowed["skills"]
    if not isinstance(may, list) or len(set(may)) != len(may) or not set(may) <= set(can):
        return "The allowed skills must be ones the agent has, each listed once."
    if type(allowed["hire"]) is not bool or type(allowed["max_open_jobs"]) is not int:
        return "The permissions are not in the expected format."
    if not 1 <= allowed["max_open_jobs"] <= 10:
        return "An agent may have between 1 and 10 open jobs."
    return ""


LOOKALIKES = str.maketrans({"0": "o", "1": "l", "i": "l", "|": "l", "5": "s", "3": "e", "@": "a", "$": "s"})


def name_shape(name: str) -> str:
    """What a name looks like at a glance: 'Qui11' and 'Quill' have the same shape."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    shape = plain.translate(LOOKALIKES).replace("rn", "m")
    return "".join(c for c in shape if c.isalnum())
