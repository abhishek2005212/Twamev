import time
from django.core.cache import cache
from .models import AdminActivityLog


def get_client_ip(request):
    """Render/Nginx proxy ke peeche se asli client IP nikalta hai."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        ip = forwarded.split(",")[0].strip()
        if ip:
            return ip
    return request.META.get("REMOTE_ADDR", "0.0.0.0")


def check_rate_limit(scope, identifier, max_requests, window_seconds):
    """
    Generic rate limiter.
    Returns: (allowed: bool, retry_after_seconds: int)
    """
    cache_key = f"rl:{scope}:{identifier}"
    now = int(time.time())
    record = cache.get(cache_key)

    if not record or now >= record.get("expires_at", 0):
        cache.set(
            cache_key,
            {"count": 1, "expires_at": now + window_seconds},
            timeout=window_seconds,
        )
        return True, 0

    if record["count"] >= max_requests:
        remaining = max(1, record["expires_at"] - now)
        return False, remaining

    record["count"] += 1
    remaining_ttl = max(1, record["expires_at"] - now)
    cache.set(cache_key, record, timeout=remaining_ttl)
    return True, 0


def check_login_lockout(scope, identifier, max_attempts=5):
    """
    Check karta hai ki account/IP temporarily locked toh nahi hai.
    Returns: (is_locked: bool, remaining_minutes: int)
    """
    cache_key = f"lock:{scope}:{identifier}"
    now = int(time.time())
    record = cache.get(cache_key)

    if not record or now >= record.get("expires_at", 0):
        return False, 0

    if record.get("attempts", 0) >= max_attempts:
        rem_sec = max(1, record["expires_at"] - now)
        rem_min = max(1, (rem_sec + 59) // 60)
        return True, rem_min

    return False, 0


def record_failed_login(scope, identifier, max_attempts=5, lockout_seconds=900):
    """Failed login count badhata hai. 5 galat tries par 15 min lock."""
    cache_key = f"lock:{scope}:{identifier}"
    now = int(time.time())
    record = cache.get(cache_key)

    if not record or now >= record.get("expires_at", 0):
        attempts = 1
    else:
        attempts = record.get("attempts", 0) + 1

    cache.set(
        cache_key,
        {"attempts": attempts, "expires_at": now + lockout_seconds},
        timeout=lockout_seconds,
    )
    remaining_attempts = max(0, max_attempts - attempts)
    return attempts, remaining_attempts


def clear_failed_login(scope, identifier):
    """Successful login par failed counter reset karta hai."""
    cache.delete(f"lock:{scope}:{identifier}")


def log_admin_action(request, action, target="", details=""):
    """Admin aur Staff ke har badlav ka security record save karta hai."""
    try:
        AdminActivityLog.objects.create(
            actor=request.user if request.user.is_authenticated else None,
            action=action[:120],
            target=str(target)[:200],
            details=str(details)[:1000],
            ip_address=get_client_ip(request),
        )
    except Exception:
        # Audit logging failure se main request crash nahi honi chahiye
        pass