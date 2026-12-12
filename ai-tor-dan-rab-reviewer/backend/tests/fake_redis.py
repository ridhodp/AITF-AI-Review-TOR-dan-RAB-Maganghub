"""Redis tiruan di memori untuk test auth: sesi refresh token dan penghitung percobaan login.

Masa berlaku kunci memakai jam tiruan (``advance``), sehingga test tidak perlu menunggu.
"""


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.expiry = {}  # kunci -> detik jam tiruan saat kunci kedaluwarsa
        self.now = 0

    def advance(self, seconds):
        """Majukan jam tiruan; kunci yang lewat masa berlakunya hilang."""
        self.now += seconds
        for key, at in list(self.expiry.items()):
            if at <= self.now:
                self.values.pop(key, None)
                self.expiry.pop(key, None)

    def setex(self, key, ttl, value):
        self.values[key] = value
        self.expiry[key] = self.now + ttl

    def get(self, key):
        return self.values.get(key)

    def incr(self, key):
        self.values[key] = str(int(self.values.get(key, 0)) + 1)
        return int(self.values[key])

    def expire(self, key, ttl):
        if key in self.values:
            self.expiry[key] = self.now + ttl

    def ttl(self, key):
        if key not in self.values:
            return -2
        return self.expiry[key] - self.now if key in self.expiry else -1

    def exists(self, key):
        return int(key in self.values)

    def delete(self, *keys):
        for key in keys:
            self.values.pop(key, None)
            self.expiry.pop(key, None)

    def scan_iter(self, pattern):
        prefix = pattern.rstrip("*")
        return iter([key for key in list(self.values) if key.startswith(prefix)])

    # Nama lama di test integrasi.
    @property
    def keys(self):
        return self.values
