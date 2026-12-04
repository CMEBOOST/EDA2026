from django.shortcuts import render
from . import services

# Create your views here.
#--config--

def realestate(request):
    listings, data_from = services.getData()
    context = {
        "challenge": services.getChallenge(),
        "data": listings,
        "data_from": data_from,     # ส่งแหล่งที่มา ("api", "cache", "database")
    }
    return render(request, "realestate/realestate.html", context)