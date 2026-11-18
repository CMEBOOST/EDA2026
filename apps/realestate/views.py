from django.shortcuts import render
import httpx
from bs4 import BeautifulSoup

from core.settings import settings

# Create your views here.
#--config--
service = settings.service_realestate
x_api_key= settings.X_API_Key
api_timeout = settings.api_timeout


def realestate(request):
    
    response = httpx.get(
    service,
    headers={"X-API-Key": x_api_key},
    timeout=api_timeout,)

    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    
    return render(request, "realestate/realestate.html", {"soup":soup})