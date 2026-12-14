from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from .forms import ProfileSettingsForm, RegistroUsuarioForm

def home(request):
    return render(request, 'home/home.html')


def register(request):
    if request.user.is_authenticated:
        return redirect('home')

    if request.method == 'POST':
        form = RegistroUsuarioForm(request.POST)
        if form.is_valid():
            form.save()
            username = form.cleaned_data.get('username')
            messages.success(request, f'Account created for {username}. You can now log in.')
            return redirect('accounts:login')
    else:
        form = RegistroUsuarioForm()

    return render(request, 'registration/register.html', {'form': form})


SHARED_ACCOUNT_MESSAGE = 'This account is shared, so its settings cannot be changed.'


def is_shared_account(user):
    return user.username in settings.COCOS_SHARED_ACCOUNTS


@login_required
def profile_settings(request):
    if is_shared_account(request.user):
        if request.method == 'POST':
            messages.error(request, SHARED_ACCOUNT_MESSAGE)
            return redirect('accounts:profile')
        return render(request, 'registration/profile.html', {'shared_account': True})

    if request.method == 'POST':
        form = ProfileSettingsForm(request.POST, user=request.user)
        if form.is_valid():
            form.save()
            if form.cleaned_data.get('new_password1'):
                update_session_auth_hash(request, request.user)
            messages.success(request, 'Profile settings updated successfully.')
            return redirect('accounts:profile')
    else:
        form = ProfileSettingsForm(user=request.user)

    return render(request, 'registration/profile.html', {'form': form})


@login_required
def password_change(request):
    if is_shared_account(request.user):
        messages.error(request, SHARED_ACCOUNT_MESSAGE)
        return redirect('accounts:profile')
    view = auth_views.PasswordChangeView.as_view(success_url=reverse_lazy('accounts:password_change_done'))
    return view(request)
