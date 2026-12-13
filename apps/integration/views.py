from django.http import HttpResponse


def integration(request):
    return HttpResponse(
        "Integration analysis is not available yet.",
        status=501,
    )
