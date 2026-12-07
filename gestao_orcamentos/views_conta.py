from django.conf import settings
from django.contrib.auth.views import PasswordResetView


class RecuperarSenhaView(PasswordResetView):
    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["recuperacao_disponivel"] = self.recuperacao_disponivel
        return contexto

    @property
    def recuperacao_disponivel(self):
        return settings.DEBUG or bool(settings.EMAIL_HOST)

    def form_valid(self, form):
        if not self.recuperacao_disponivel:
            return self.form_invalid(form)
        return super().form_valid(form)
