"""Record successful staff page views using the shared opt-in activity audit."""


class BookingActivityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        profile = getattr(request, "_booking_activity_profile", None)
        match = getattr(request, "resolver_match", None)
        if (profile is not None and request.method == "GET" and response.status_code == 200
                and response.get("Content-Type", "").startswith("text/html")
                and match is not None and match.namespace == "scheduling"
                and request.user.is_authenticated):
            from core.views_school_common import _log_page_view
            _log_page_view(request, profile.school, "bookings_" + match.url_name,
                           scheduling_profile_id=profile.pk)
        return response
