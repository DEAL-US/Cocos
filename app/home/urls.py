from django.urls import include, path
from . import views

urlpatterns = [
    path(
        'accounts/',
        include(
            (
                [
                    path('password_change/', views.password_change, name='password_change'),
                    path('', include('django.contrib.auth.urls')),
                    path('register/', views.register, name='register'),
                    path('profile/', views.profile_settings, name='profile'),
                ],
                'accounts',
            ),
            namespace='accounts',
        ),
    ),
    path('', views.home, name='home'),
]