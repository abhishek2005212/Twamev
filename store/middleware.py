import time
from django.conf import settings
from django.contrib.sessions.middleware import SessionMiddleware
from django.utils.cache import patch_vary_headers
from django.utils.http import http_date


class SeparateDeskSessionMiddleware(SessionMiddleware):
    """
    /tvamev-desk/ ke liye alag session cookie use karta hai,
    taaki Admin login aur Customer login ek-doosre ko logout na karein.
    """

    def _is_desk(self, request):
        return request.path.startswith("/tvamev-desk/")

    def _cookie_name(self, request):
        if self._is_desk(request):
            return "tvamev_desk_sessionid"
        return settings.SESSION_COOKIE_NAME

    def process_request(self, request):
        session_key = request.COOKIES.get(self._cookie_name(request))
        request.session = self.SessionStore(session_key)

    def process_response(self, request, response):
        try:
            accessed = request.session.accessed
            modified = request.session.modified
            empty = request.session.is_empty()
        except AttributeError:
            return response

        is_desk = self._is_desk(request)
        cookie_name = self._cookie_name(request)
        cookie_path = "/tvamev-desk/" if is_desk else settings.SESSION_COOKIE_PATH

        if cookie_name in request.COOKIES and empty:
            response.delete_cookie(
                cookie_name,
                path=cookie_path,
                domain=settings.SESSION_COOKIE_DOMAIN,
                samesite=settings.SESSION_COOKIE_SAMESITE,
            )
            patch_vary_headers(response, ("Cookie",))
        else:
            if accessed:
                patch_vary_headers(response, ("Cookie",))
            if (modified or settings.SESSION_SAVE_EVERY_REQUEST) and not empty:
                if request.session.get_expire_at_browser_close():
                    max_age = None
                    expires = None
                else:
                    max_age = request.session.get_expiry_age()
                    expires = http_date(time.time() + max_age)

                if response.status_code < 500:
                    request.session.save()
                    response.set_cookie(
                        cookie_name,
                        request.session.session_key,
                        max_age=max_age,
                        expires=expires,
                        domain=settings.SESSION_COOKIE_DOMAIN,
                        path=cookie_path,
                        secure=settings.SESSION_COOKIE_SECURE or None,
                        httponly=settings.SESSION_COOKIE_HTTPONLY or None,
                        samesite=settings.SESSION_COOKIE_SAMESITE,
                    )
        return response