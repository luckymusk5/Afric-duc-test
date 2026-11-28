from django.contrib import admin
from django.urls import path,include
from passage.views import ThrottledLoginView,MFATokenRefreshView,logout
urlpatterns=[path('admin/',admin.site.urls),path('api/auth/login/',ThrottledLoginView.as_view(),name='token_obtain_pair'),path('api/auth/refresh/',MFATokenRefreshView.as_view()),path('api/auth/logout/',logout),path('api/',include('passage.urls'))]
