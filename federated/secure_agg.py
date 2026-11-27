"""Secure aggregation: the server learns only the SUM of the hospitals' updates.

Simplified version of the pairwise-masking protocol of Bonawitz et al.
("Practical Secure Aggregation for Privacy-Preserving Machine Learning", 2017):

1. Every hospital creates an X25519 key pair and publishes only its PUBLIC key
   (the server relays public keys but cannot derive any shared secret).
2. Each pair of hospitals (i, j) computes the same shared secret with
   Diffie-Hellman, and expands it with HKDF-SHA256 into a random mask - a fresh
   mask for every round and every kind of message.
3. Hospital i ADDS the mask it shares with each hospital j that sorts after it,
   and SUBTRACTS the mask it shares with each hospital that sorts before it.
4. The server adds up all masked vectors: every mask appears once with + and
   once with -, so they cancel exactly and only the true sum remains.

Numbers are encoded as 64-bit fixed-point integers and added modulo 2^64, so
cancellation is exact (no floating-point rounding) and a single masked vector
is indistinguishable from random noise.

Not covered here (a real deployment would add them): recovering when a
hospital drops out mid-round (secret-sharing of keys) and authenticating the
public keys (e.g. certificates), which stops a malicious server from
substituting its own keys.
"""
import numpy as np
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

FRACTION_BITS = 24                      # fixed-point precision: 2^-24 ≈ 6e-8
SCALE = float(1 << FRACTION_BITS)
SCHEME = "Pairwise masking · X25519 key agreement · HKDF-SHA256 masks · 64-bit fixed point"


def encode(values):
    """Floats -> uint64 fixed point (negative numbers wrap, as in two's complement)."""
    return np.round(np.asarray(values, dtype=float) * SCALE).astype(np.int64).view(np.uint64)


def decode(encoded):
    return encoded.view(np.int64).astype(float) / SCALE


class KeyPair:
    """One hospital's long-term X25519 key pair. The private key never leaves the hospital."""

    def __init__(self):
        self._private = X25519PrivateKey.generate()
        self.public_bytes = self._private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)

    def shared_secret(self, peer_public_bytes):
        return self._private.exchange(X25519PublicKey.from_public_bytes(peer_public_bytes))


def _mask(shared_secret, length, context):
    """Expand a pairwise secret into `length` random uint64 values for this round/purpose."""
    raw = HKDF(algorithm=hashes.SHA256(), length=8 * length, salt=None,
               info=context.encode("utf-8")).derive(shared_secret)
    return np.frombuffer(raw, dtype=np.uint64).copy()


def mask_vector(values, my_id, keypair, peer_public_keys, context):
    """Run inside a hospital: return its vector encoded and masked for the server.
    `peer_public_keys` = {hospital_id: public_bytes} for every OTHER participant."""
    out = encode(values)
    for peer_id, peer_pub in peer_public_keys.items():
        if peer_id == my_id:
            continue
        m = _mask(keypair.shared_secret(peer_pub), len(out), context)
        if my_id < peer_id:
            out = out + m        # uint64 arithmetic wraps modulo 2^64
        else:
            out = out - m
    return out


def aggregate(masked_vectors):
    """Run on the server: sum the masked vectors - the masks cancel, leaving the true sum."""
    total = np.zeros_like(masked_vectors[0])
    for v in masked_vectors:
        total = total + v
    return decode(total)
