from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Cliente, Despesa, Orcamento, Pagamento, Pedido, RelatorioFinanceiro


class TesteLixeiraFinanceiro(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user("operador")
        hoje = timezone.localdate()
        cls.despesa = Despesa.objects.create(descricao="Despesa de teste", data=hoje, valor="40.00")
        cls.relatorio = RelatorioFinanceiro.objects.create(
            nome="Relatório de teste", inicio=hoje - timedelta(days=1), fim=hoje,
        )
        cliente = Cliente.objects.create(nome="Cliente de teste", telefone="12987654321")
        orcamento = Orcamento.objects.create(
            cliente=cliente, cliente_nome=cliente.nome, validade=hoje, status="APROVADO",
        )
        pedido = Pedido.objects.create(
            orcamento=orcamento, cliente=cliente, cliente_nome=cliente.nome,
            subtotal=100, desconto=0, frete=0, total=100,
        )
        cls.pagamento = Pagamento.objects.create(
            pedido=pedido, forma="PIX", valor="72.54", recebido_em=hoje,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def restaurar(self, tipo, pk):
        lixeira = reverse("lixeira", query={"tipo": tipo})
        url = reverse("lixeira_acao", args=[tipo, pk, "restaurar"])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertRedirects(self.client.post(url), lixeira)

    def test_despesa_sai_da_lista_e_dos_totais_ate_ser_restaurada(self):
        despesas = reverse("despesas")
        detalhe = reverse("relatorio_financeiro", args=[self.relatorio.pk])
        editar = reverse("despesa_editar", args=[self.despesa.pk])
        excluir = reverse("despesa_excluir", args=[self.despesa.pk])
        lixeira = reverse("lixeira", query={"tipo": "despesas"})

        self.assertEqual(self.client.get(detalhe).context["resultado"], Decimal("32.54"))
        self.assertContains(self.client.get(excluir), "Enviar despesa à Lixeira")
        self.despesa.refresh_from_db()
        self.assertFalse(self.despesa.na_lixeira)

        self.assertRedirects(self.client.post(excluir), despesas)
        self.assertRedirects(self.client.post(excluir), despesas)
        self.despesa.refresh_from_db()
        self.assertTrue(self.despesa.na_lixeira)
        self.assertNotContains(self.client.get(despesas), self.despesa.descricao)
        self.assertContains(self.client.get(lixeira), self.despesa.descricao)
        self.assertEqual(self.client.get(editar).status_code, 404)
        self.assertEqual(self.client.post(editar, {
            "descricao": "Dados de um formulário antigo", "data": self.despesa.data, "valor": "13,50",
        }).status_code, 404)
        self.assertEqual(self.client.get(detalhe).context["resultado"], Decimal("72.54"))

        self.restaurar("despesas", self.despesa.pk)
        self.assertContains(self.client.get(despesas), self.despesa.descricao)
        self.assertNotContains(self.client.get(lixeira), self.despesa.descricao)
        self.assertEqual(self.client.get(detalhe).context["resultado"], Decimal("32.54"))
        self.assertRedirects(self.client.post(editar, {
            "descricao": self.despesa.descricao, "data": self.despesa.data, "valor": "35,50",
        }), despesas)
        self.assertEqual(self.client.get(detalhe).context["resultado"], Decimal("37.04"))

    def test_relatorio_restaura_nome_periodo_e_preserva_lancamentos(self):
        pk = self.relatorio.pk
        lista = reverse("relatorios_financeiros")
        detalhe = reverse("relatorio_financeiro", args=[pk])
        editar = reverse("relatorio_financeiro_editar", args=[pk])
        excluir = reverse("relatorio_financeiro_excluir", args=[pk])
        lixeira = reverse("lixeira", query={"tipo": "relatorios_financeiros"})

        self.assertContains(self.client.get(excluir), "Enviar relatório à Lixeira")
        self.assertRedirects(self.client.post(excluir), lista)
        self.assertNotContains(self.client.get(lista), self.relatorio.nome)
        self.assertContains(self.client.get(lixeira), self.relatorio.nome)
        self.assertEqual(self.client.get(detalhe).status_code, 404)
        self.assertEqual(self.client.get(editar).status_code, 404)
        self.assertTrue(Despesa.objects.filter(pk=self.despesa.pk, na_lixeira=False).exists())
        self.assertTrue(Pagamento.objects.filter(pk=self.pagamento.pk, na_lixeira=False).exists())

        self.restaurar("relatorios_financeiros", pk)
        self.assertContains(self.client.get(lista), self.relatorio.nome)
        resposta = self.client.get(detalhe)
        restaurado = resposta.context["relatorio"]
        self.assertEqual(restaurado.nome, self.relatorio.nome)
        self.assertEqual((restaurado.inicio, restaurado.fim), (self.relatorio.inicio, self.relatorio.fim))
        self.assertEqual(resposta.context["resultado"], Decimal("32.54"))
        novo_fim = restaurado.fim + timedelta(days=1)
        self.assertRedirects(self.client.post(editar, {
            "nome": "Relatório atualizado", "inicio": restaurado.inicio, "fim": novo_fim,
        }), detalhe)
        self.assertContains(self.client.get(detalhe), "Relatório atualizado")
