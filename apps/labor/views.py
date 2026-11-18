from django.shortcuts import render
from . import services

# Create your views here.


def get_labor_companies(request):
    data, data_from = services.get_labor_companies()
    context = {
        "data": data,
        "data_from": data_from,  # แหล่งที่มาของข้อมูล ("api", "cache", "database")
    }
    return render(request, "labor/labor.html", context)
