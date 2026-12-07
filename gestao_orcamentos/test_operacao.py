from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    Cliente, MaterialPreco, MovimentoEstoque, Orcamento, OrdemProducao,
    Pagamento, PecaEstoque, Pedido, TabelaPreco,
)
from .operacoes import saldo_pago


class TesteOperacao(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user("operador")
        cls.cliente = Cliente.objects.create(nome="Cliente de teste", telefone="12987654321")
        tabela = TabelaPreco.objects.create(nome="Tabela de teste")
        cls.material = MaterialPreco.objects.create(
            tabela=tabela, nome="Chapa de teste", unidade="METRO", preco_atual=10,
        )
        orcamento = Orcamento.objects.create(
            cliente=cls.cliente, cliente_nome=cls.cliente.nome,
            validade=timezone.localdate(), status="APROVADO",
        )
        cls.pedido = Pedido.objects.create(
            orcamento=orcamento, cliente=cls.cliente, cliente_nome=cls.cliente.nome,
            subtotal=100, desconto=0, frete=0, total=100,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def lixeira(self, tipo, objeto, acao):
        url = reverse("lixeira_acao", args=[tipo, objeto.pk, acao])
        self.assertEqual(self.client.post(url).status_code, 302)
        objeto.refresh_from_db()

    def test_pedido_na_lixeira_aparece_no_historico_e_pode_ser_restaurado(self):
        self.lixeira("pedidos", self.pedido, "excluir")
        self.assertTrue(self.pedido.na_lixeira)
        self.assertNotContains(self.client.get(reverse("pedidos")), str(self.pedido))
        historico = self.client.get(reverse("historico_cliente", args=[self.cliente.pk]))
        self.assertContains(historico, str(self.pedido))
        self.assertContains(historico, "Na lixeira")
        detalhe = self.client.get(reverse("pedido_detalhe", args=[self.pedido.pk]))
        self.assertContains(detalhe, "Restaurar na lixeira")
        self.lixeira("pedidos", self.pedido, "restaurar")
        self.assertFalse(self.pedido.na_lixeira)
        self.assertContains(self.client.get(reverse("pedidos")), str(self.pedido))
        self.assertEqual(self.pedido.eventos.count(), 2)

    def test_pagamentos_parciais_exclusao_e_restauracao(self):
        url = reverse("financeiro_detalhe", args=[self.pedido.pk])
        dados = {"forma": "PIX", "valor": "33,45", "recebido_em": timezone.localdate()}
        self.assertEqual(self.client.post(url, dados).status_code, 302)
        pagamento = Pagamento.objects.get()
        self.assertEqual(saldo_pago(self.pedido), Decimal("33.45"))
        self.assertContains(self.client.get(url), "66,55")
        self.assertContains(self.client.get(reverse("financeiro")), "Parcial")
        self.lixeira("pedidos", self.pedido, "excluir")
        self.assertFalse(self.pedido.na_lixeira)
        self.lixeira("recebimentos", pagamento, "excluir")
        self.assertEqual(saldo_pago(self.pedido), Decimal("0"))
        self.assertEqual(self.client.post(url, {**dados, "valor": "100,00"}).status_code, 302)
        self.lixeira("recebimentos", pagamento, "restaurar")
        self.assertTrue(pagamento.na_lixeira)
        segundo = Pagamento.objects.exclude(pk=pagamento.pk).get()
        self.lixeira("recebimentos", segundo, "excluir")
        self.lixeira("recebimentos", pagamento, "restaurar")
        self.assertEqual(saldo_pago(self.pedido), Decimal("33.45"))

    def test_saldo_estoque_impede_exclusao_que_gera_valor_negativo(self):
        self.assertEqual(self.client.post(reverse("estoque"), {
            "identificacao": "B-01", "tipo": "BOBINA", "material": self.material.pk,
        }).status_code, 302)
        peca = PecaEstoque.objects.get()
        url = reverse("estoque_detalhe", args=[peca.pk])
        self.assertEqual(self.client.post(url, {"tipo": "ENTRADA", "quantidade": "10,125"}).status_code, 302)
        self.assertEqual(self.client.post(url, {"tipo": "SAIDA", "quantidade": "3,125"}).status_code, 302)
        entrada = MovimentoEstoque.objects.get(tipo="ENTRADA")
        saida = MovimentoEstoque.objects.get(tipo="SAIDA")
        self.assertEqual(peca.saldo(), Decimal("7"))
        self.lixeira("movimentos", entrada, "excluir")
        self.assertFalse(entrada.na_lixeira)
        self.lixeira("movimentos", saida, "excluir")
        self.assertEqual(peca.saldo(), Decimal("10.125"))
        self.lixeira("movimentos", entrada, "excluir")
        self.assertEqual(peca.saldo(), Decimal("0"))
        self.lixeira("movimentos", saida, "restaurar")
        self.assertTrue(saida.na_lixeira)
        self.lixeira("movimentos", entrada, "restaurar")
        self.lixeira("movimentos", saida, "restaurar")
        self.assertContains(self.client.get(url), "7 m")

    def test_ordem_producao_vinculada_preserva_pedido(self):
        url = reverse("producao")
        self.assertEqual(self.client.post(url, {
            "pedido": self.pedido.pk, "instrucoes": "Conferir o corte.",
        }).status_code, 302)
        ordem = OrdemProducao.objects.get()
        self.assertContains(self.client.get(reverse("ordem_detalhe", args=[ordem.pk])), "Conferir o corte.")
        self.lixeira("producao", ordem, "excluir")
        self.assertTrue(ordem.na_lixeira)
        self.lixeira("producao", ordem, "restaurar")
        self.assertFalse(ordem.na_lixeira)
        self.assertEqual(ordem.pedido_id, self.pedido.pk)

    def test_cliente_pode_ser_restaurado_e_acesso_exige_autenticacao(self):
        alvo = reverse("lixeira_acao", args=["clientes", self.cliente.pk, "restaurar"])
        self.assertEqual(self.client.get(alvo).status_code, 405)
        self.client.post(reverse("excluir_cliente", args=[self.cliente.pk]))
        self.assertContains(self.client.get(reverse("lixeira", query={"tipo": "clientes"})), self.cliente.nome)
        self.client.logout()
        self.assertEqual(self.client.post(alvo).status_code, 302)
        self.cliente.refresh_from_db()
        self.assertFalse(self.cliente.ativo)
        self.client.force_login(self.usuario)
        self.lixeira("clientes", self.cliente, "restaurar")
        self.assertTrue(self.cliente.ativo)

    def test_cadastrar_material_em_portugues_e_restaurar(self):
        url = reverse("cadastros_materiais")
        self.assertContains(self.client.get(url), "Novo cadastro")
        self.assertEqual(self.client.post(url, {
            "tabela": self.material.tabela_id, "nome": "Galvanizado de teste",
            "ct": "30", "unidade": "METRO", "preco_atual": "24,50",
        }).status_code, 302)
        material = MaterialPreco.objects.get(nome="Galvanizado de teste")
        self.assertEqual(material.preco_atual, Decimal("24.50"))
        self.lixeira("materiais", material, "excluir")
        self.assertFalse(material.ativo)
        self.assertNotContains(self.client.get(url), material.nome)
        self.lixeira("materiais", material, "restaurar")
        self.assertContains(self.client.get(url), material.nome)
