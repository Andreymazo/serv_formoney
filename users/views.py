from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import connection
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse

from users.forms import MyRegForm
from users.func_for_help import get_random_code
from users.models import CustomUser


class CustomLoginView(LoginView):
    authentication_form = AuthenticationForm
    model = CustomUser


def log_out(request):
    if request.user.is_authenticated:
        logout(request)
    return HttpResponseRedirect(reverse('users:login'))


def my_registration(request):
    if request.user.is_authenticated:
        return HttpResponseRedirect(reverse('users:home'))

    if request.method == 'POST':
        form = MyRegForm(request.POST)
        if form.is_valid():
            password1 = form.cleaned_data.get('password1')
            password2 = form.cleaned_data.get('password2')
            email = form.cleaned_data.get('email')
            phone_number = form.cleaned_data.get('phone_number')

            if CustomUser.objects.filter(Q(email=email) | Q(phone_number=phone_number)).exists():
                messages.error(request, 'Аккаунт с таким email или телефоном уже существует.')
                return HttpResponseRedirect(reverse('users:login'))

            if password1 != password2:
                messages.warning(request, 'Пароли не совпадают.')
                return render(request, 'users/templates/registration/register.html', {'form': form})

            code = get_random_code()
            link = reverse('users:confirm_reg', kwargs={'code': code, 'email': email})
            base_url = (settings.BASE_URL or 'http://127.0.0.1:8000').rstrip('/')

            sent = send_mail(
                subject='Подтвердите почту',
                message=f'Для завершения регистрации перейдите по ссылке: {base_url}{link}',
                recipient_list=[email],
                from_email=settings.EMAIL_HOST_USER,
                fail_silently=True,
            )

            if sent:
                cache.set(
                    f'reg_data_{email}',
                    {
                        'code': str(code),
                        'email': email,
                        'phone_num': phone_number,
                        'password': password1,
                    },
                    timeout=100,
                )
                request.session['pending_reg_email'] = email
                return HttpResponseRedirect(reverse('users:notify_html'))

            messages.error(request, 'Не удалось отправить письмо. Попробуйте ещё раз.')
            return HttpResponseRedirect(reverse('users:my_registration'))
    else:
        form = MyRegForm()

    return render(request, 'users/templates/registration/register.html', {'form': form})


def notify_html(request):
    email = request.session.get('pending_reg_email')
    reg_data = cache.get(f'reg_data_{email}') if email else None

    if not reg_data:
        messages.error(request, 'Время подтверждения истекло. Пройдите регистрацию заново.')
        return HttpResponseRedirect(reverse('users:my_registration'))

    context = {
        'email': reg_data.get('email'),
        'phone_num': reg_data.get('phone_num'),
    }
    return render(request, 'users/templates/registration/notify.html', context=context)


def confirm_reg_email(request, code, email):
    reg_data = cache.get(f'reg_data_{email}')

    if not reg_data or str(reg_data.get('code')) != str(code):
        messages.error(
            request,
            'Вы перешли по недействительной или устаревшей ссылке. Заполните форму регистрации заново.',
        )
        return HttpResponseRedirect(reverse('users:my_registration'))

    request.session['confirmed_reg_email'] = email
    return HttpResponseRedirect(reverse('users:send_sms'))


def send_sms(request):
    """Завершение регистрации после подтверждения email (заготовка под SMS-подтверждение)."""
    email = request.session.get('confirmed_reg_email')
    reg_data = cache.get(f'reg_data_{email}') if email else None

    if not reg_data:
        messages.error(
            request,
            'Время сессии регистрации истекло. Войдите в аккаунт или начните регистрацию заново.',
        )
        return HttpResponseRedirect(reverse('users:login'))

    customuser = CustomUser.objects.create_user(
        email=reg_data['email'],
        phone_number=reg_data['phone_num'],
        password=reg_data['password'],
    )
    cache.delete(f'reg_data_{email}')
    request.session.pop('pending_reg_email', None)
    request.session.pop('confirmed_reg_email', None)

    login(request=request, user=customuser)

    context = {
        'email': customuser.email,
        'phone_num': customuser.phone_number,
        'user': customuser,
        'user_id': customuser.id,
    }
    return render(request, 'users/templates/registration/hello.html', context=context)


@login_required
def delete_query_table(request):
    with connection.cursor() as cursor:
        cursor.execute('TRUNCATE TABLE services_query RESTART IDENTITY;')
    return HttpResponseRedirect(reverse('users:home'))


def home(request):
    return render(request, 'users/templates/registration/hello.html')
