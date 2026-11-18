from django.shortcuts import render
from . import services

# Create your views here.


def get_labor_companies(request):
    context = {"data": services.get_labor_companies()}
    print(context)
    return render(request, "labor/labor.html", context)