import time
import datetime
import google.auth._helpers
import google.auth.jwt

# Calculate offset: 1 year (365 days)
OFFSET_SECONDS = 365 * 24 * 60 * 60

# --- PART 1: Patch time.time ---
# This makes time.time() return 2025.
# Necessary because some libraries use time.time() directly.
_original_time = time.time

def patched_time():
    return _original_time() - OFFSET_SECONDS

time.time = patched_time
print(f"[TimePatch] Patched time.time(). Offset: -{OFFSET_SECONDS}s")

# --- PART 2: Patch google.auth._helpers.utcnow ---
# This ensures Service Account JWTs are signed with 'iat' = 2025.
# This prevents "Token used too early" / "Future Token" rejection from Google Servers.
_original_utcnow = google.auth._helpers.utcnow

def patched_utcnow():
    return _original_utcnow() - datetime.timedelta(seconds=OFFSET_SECONDS)

google.auth._helpers.utcnow = patched_utcnow
print("[TimePatch] Patched google.auth._helpers.utcnow() to 2025.")

# --- PART 3: Patch google.auth.jwt.decode with Leeway ---
# This ensures that when the Backend (2025) validates a Frontend Token (2026),
# it accepts the "future" 'iat' because of the massive leeway.
_original_decode = google.auth.jwt.decode

def patched_decode(token, certs, verify=True, **kwargs):
    # Set default leeway to ~1 year + buffer if not provided
    # This allows tokens issued in 2026 to be accepted by our 2025 clock.
    if 'leeway' not in kwargs:
        kwargs['leeway'] = OFFSET_SECONDS + 3600 # 1 year + 1 hour buffer
        print("[TimePatch] Added leeway to jwt.decode for verification.")
    
    return _original_decode(token, certs, verify=verify, **kwargs)

google.auth.jwt.decode = patched_decode
print("[TimePatch] Patched google.auth.jwt.decode with huge leeway.")
