from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_HOST="smtp.exemplo.test",
)
class FluxosDaContaTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(
            username="operador",
            email="operador@exemplo.test",
            password="Coruja-Cinza-42",
        )

    def test_sair_exige_post_e_csrf_e_encerra_sessao(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.usuario)
        for rota in ("painel", "orcamentos"):
            pagina = cliente.get(reverse(rota))
            self.assertContains(pagina, 'action="/sair/"')
        self.assertEqual(cliente.get(reverse("sair")).status_code, 405)
        self.assertEqual(cliente.post(reverse("sair")).status_code, 403)
        self.assertEqual(cliente.get(reverse("painel")).status_code, 200)

        resposta = cliente.post(
            reverse("sair"),
            {"csrfmiddlewaretoken": cliente.cookies["csrftoken"].value},
        )
        self.assertRedirects(resposta, reverse("login"))
        self.assertRedirects(cliente.get(reverse("painel")), "/?next=/painel/")

    def test_email_conta_ativa_permite_redefinir_senha_uma_vez(self):
        pagina = self.client.get(reverse("login"))
        self.assertContains(pagina, 'href="/esqueci-minha-senha/"')
        resposta = self.client.post(
            reverse("recuperar_senha"), {"email": "operador@exemplo.test"}, secure=True
        )
        self.assertRedirects(resposta, reverse("recuperacao_solicitada"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["operador@exemplo.test"])

        link = next(linha for linha in mail.outbox[0].body.splitlines() if linha.startswith("https://"))
        url = urlsplit(link).path
        pagina = self.client.get(url, follow=True, secure=True)
        self.assertContains(pagina, "Confirme a nova senha")
        formulario = pagina.redirect_chain[-1][0]

        resposta = self.client.post(
            formulario, {"new_password1": "123", "new_password2": "123"}, secure=True
        )
        self.assertTrue(resposta.context["form"]["new_password2"].errors)
        resposta = self.client.post(
            formulario,
            {"new_password1": "Horizonte-Cedro-74!", "new_password2": "Horizonte-Cedro-74!"},
            secure=True,
        )
        self.assertRedirects(resposta, reverse("senha_redefinida"))
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password("Horizonte-Cedro-74!"))
        self.assertFalse(self.usuario.check_password("Coruja-Cinza-42"))
        self.assertContains(self.client.get(url, secure=True), "já foi usado ou expirou")

    def test_endereco_desconhecido_tem_mesma_resposta_e_nao_recebe_email(self):
        resposta = self.client.post(
            reverse("recuperar_senha"), {"email": "nao-cadastrado@exemplo.test"}
        )
        self.assertRedirects(resposta, reverse("recuperacao_solicitada"))
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(DEBUG=False, EMAIL_HOST="")
    def test_producao_sem_smtp_apresenta_indisponibilidade(self):
        url = reverse("recuperar_senha")
        self.assertContains(self.client.get(url), "está indisponível")
        resposta = self.client.post(url, {"email": self.usuario.email})
        self.assertContains(resposta, "está indisponível")
        self.assertEqual(len(mail.outbox), 0)
