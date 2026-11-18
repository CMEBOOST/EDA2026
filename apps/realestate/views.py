from django.shortcuts import render
from . import services

# Create your views here.
#--config--

def realestate(request):
    context = {
        "challenge": services.getChallenge(),
        "data": services.getData(),
    }
    return render(request, "realestate/realestate.html", context)