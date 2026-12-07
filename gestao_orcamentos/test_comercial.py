from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, Client as WebClient
from django.urls import reverse
from django.utils import timezone
from .models import (
    Cliente,
    TabelaPreco,
    MaterialPreco,
    Orcamento,
    ItemOrcamento,
    Pedido,
    ItemPedido,
    EventoComercial,
    OrdemProducao,
    PecaEstoque,
)
from .services_comercial import (
    salvar_orcamento,
    mudar_orcamento,
    converter_em_pedido,
    alterar_pedido,
)
from .forms_comercial import ItensFormSet


class TesteComercial(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="operador", password="teste123456"
        )
        self.client.force_login(self.user)
        self.cliente = Cliente.objects.create(
            nome="Cliente de teste", telefone="12999998888"
        )
        self.tabela = TabelaPreco.objects.create(nome="Tabela de teste")
        self.metro = MaterialPreco.objects.create(
            tabela=self.tabela,
            nome="Galvalume",
            ct="28",
            unidade="METRO",
            preco_atual="10.38",
        )
        self.unidade = MaterialPreco.objects.create(
            tabela=self.tabela,
            nome="Parafuso",
            ct="",
            unidade="UNIDADE",
            preco_atual="24.00",
        )
        self.dados = {
            "cliente": self.cliente,
            "validade": timezone.localdate() + timedelta(days=7),
            "desconto": Decimal("1.00"),
            "frete": Decimal("5.00"),
            "observacoes": "Teste",
        }
        self.itens = [
            {
                "material": self.metro,
                "quantidade": Decimal("2.500"),
                "preco_unitario": None,
            }
        ]

    def criar(self):
        return salvar_orcamento(self.dados, self.itens, self.user)

    def aprovado(self):
        o = self.criar()
        o = mudar_orcamento(o.pk, "emitir", o.versao, self.user)
        return mudar_orcamento(o.pk, "aprovar", o.versao, self.user)

    def pedido(self):
        o = self.aprovado()
        return converter_em_pedido(o.pk, o.versao, self.user)

    def post_dados(self):
        return {
            "cliente": str(self.cliente.pk),
            "validade": str(self.dados["validade"]),
            "desconto_percentual": "25,00",
            "frete": "5,00",
            "observacoes": "Teste",
            "itens-TOTAL_FORMS": "1",
            "itens-INITIAL_FORMS": "0",
            "itens-MIN_NUM_FORMS": "1",
            "itens-MAX_NUM_FORMS": "100",
            "itens-0-material": str(self.metro.pk),
            "itens-0-quantidade": "2,500",
            "itens-0-preco_unitario": "",
        }

    def test_calculo_e_snapshot(self):
        o = self.criar()
        self.assertEqual(o.subtotal, Decimal("25.95"))
        self.assertEqual(o.total, Decimal("29.95"))
        self.assertEqual(o.itens.get().preco_unitario, Decimal("10.38"))
        self.assertEqual(o.criado_por, self.user)

    def test_preco_negociado(self):
        self.itens[0]["preco_unitario"] = Decimal("8.00")
        self.assertEqual(self.criar().subtotal, Decimal("20.00"))

    def test_arredondamento_meio_centavo(self):
        self.dados["desconto"] = 0
        self.itens[0].update(
            quantidade=Decimal("0.005"), preco_unitario=Decimal("1.00")
        )
        self.assertEqual(self.criar().subtotal, Decimal("0.01"))

    def test_unidade_fracionaria_bloqueada(self):
        self.itens[0]["material"] = self.unidade
        with self.assertRaises(ValidationError):
            self.criar()
        self.assertFalse(Orcamento.objects.exists())

    def test_desconto_excessivo(self):
        self.dados["desconto"] = Decimal("30")
        with self.assertRaises(ValidationError):
            self.criar()

    def test_material_inativo(self):
        self.metro.ativo = False
        self.metro.save()
        with self.assertRaises(ValidationError):
            self.criar()

    def test_tabela_inativa(self):
        self.tabela.ativa = False
        self.tabela.save()
        with self.assertRaises(ValidationError):
            self.criar()

    def test_cliente_inativo(self):
        self.cliente.ativo = False
        self.cliente.save()
        with self.assertRaises(ValidationError):
            self.criar()

    def test_zero_e_negativo(self):
        for numero in ["0", "-1"]:
            self.itens[0]["quantidade"] = Decimal(numero)
            with self.assertRaises(ValidationError):
                self.criar()

    def test_sem_itens(self):
        self.itens = []
        with self.assertRaises(ValidationError):
            self.criar()

    def test_edicao_rascunho(self):
        o = self.criar()
        self.dados["versao"] = o.versao
        self.itens[0]["quantidade"] = Decimal("3")
        novo = salvar_orcamento(self.dados, self.itens, self.user, o.pk)
        self.assertEqual(novo.itens.count(), 1)
        self.assertEqual(novo.subtotal, Decimal("31.14"))

    def test_aba_antiga_bloqueada(self):
        o = self.criar()
        self.dados["versao"] = 0
        with self.assertRaises(ValidationError):
            salvar_orcamento(self.dados, self.itens, self.user, o.pk)

    def test_emitido_nao_edita(self):
        o = self.criar()
        o = mudar_orcamento(o.pk, "emitir", o.versao, self.user)
        self.dados["versao"] = o.versao
        with self.assertRaises(ValidationError):
            salvar_orcamento(self.dados, self.itens, self.user, o.pk)

    def test_preserva_preco_e_cliente_apos_mudancas(self):
        o = self.aprovado()
        self.metro.preco_atual = 99
        self.metro.nome = "Alterado"
        self.metro.save()
        self.cliente.nome = "Outro nome"
        self.cliente.save()
        p = converter_em_pedido(o.pk, o.versao, self.user)
        self.assertEqual(p.total, Decimal("29.95"))
        self.assertEqual(p.cliente_nome, "Cliente de teste")
        self.assertEqual(p.itens.get().preco_unitario, Decimal("10.38"))
        self.assertEqual(p.itens.get().descricao, "Galvalume - CT 28")

    def test_pedido_unico(self):
        o = self.aprovado()
        p = converter_em_pedido(o.pk, o.versao, self.user)
        outro = converter_em_pedido(o.pk, o.versao, self.user)
        self.assertEqual(p.pk, outro.pk)
        self.assertEqual(Pedido.objects.count(), 1)

    def test_rascunho_nao_vira_pedido(self):
        o = self.criar()
        with self.assertRaises(ValidationError):
            converter_em_pedido(o.pk, o.versao, self.user)

    def test_transicoes_pedido(self):
        p = self.pedido()
        for destino in ["EM_PRODUCAO", "PRONTO", "ENTREGUE"]:
            p = alterar_pedido(p.pk, {"versao": p.versao}, self.user, destino)
        self.assertEqual(p.status, "ENTREGUE")
        with self.assertRaises(ValidationError):
            alterar_pedido(p.pk, {"versao": p.versao}, self.user, "CANCELADO")

    def test_nao_pula_etapas(self):
        p = self.pedido()
        with self.assertRaises(ValidationError):
            alterar_pedido(p.pk, {"versao": p.versao}, self.user, "ENTREGUE")

    def test_cancelamento_preserva_documentos(self):
        p = self.pedido()
        p = alterar_pedido(p.pk, {"versao": p.versao}, self.user, "CANCELADO")
        self.assertTrue(ItemPedido.objects.filter(pedido=p).exists())
        self.assertTrue(Orcamento.objects.filter(pk=p.orcamento_id).exists())
        self.assertTrue(p.eventos.exists())

    def test_falha_item_rollback(self):
        with patch.object(
            ItemOrcamento, "save", side_effect=RuntimeError("Falha simulada")
        ):
            with self.assertRaises(RuntimeError):
                self.criar()
        self.assertFalse(Orcamento.objects.exists())
        self.assertFalse(EventoComercial.objects.exists())

    def test_paginas_renderizam(self):
        p = self.pedido()
        for url in [
            reverse("orcamentos"),
            reverse("pedidos"),
            reverse("orcamento_novo"),
            reverse("orcamento_detalhe", args=[p.orcamento_id]),
            reverse("pedido_detalhe", args=[p.pk]),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_criacao_pelo_formulario(self):
        r = self.client.post(reverse("orcamento_novo"), self.post_dados())
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Orcamento.objects.get().total, Decimal("24.46"))

    def test_total_adulterado_ignorado(self):
        dados = self.post_dados()
        dados["total"] = "0,01"
        self.client.post(reverse("orcamento_novo"), dados)
        self.assertEqual(Orcamento.objects.get().total, Decimal("24.46"))

    def test_filtro_cliente(self):
        self.criar()
        self.assertContains(
            self.client.get(reverse("orcamentos"), {"busca": "Cliente de teste"}),
            "ORC-",
        )
        self.assertContains(
            self.client.get(reverse("orcamentos"), {"busca": "inexistente"}),
            "Nenhum registro encontrado",
        )

    def test_alteracoes_exigem_post(self):
        p = self.pedido()
        self.assertEqual(
            self.client.get(
                reverse("orcamento_acao", args=[p.orcamento_id])
            ).status_code,
            405,
        )
        self.assertEqual(
            self.client.get(reverse("pedido_acao", args=[p.pk])).status_code, 405
        )

    def test_login_e_csrf(self):
        p = self.pedido()
        self.client.logout()
        self.assertEqual(self.client.get(reverse("orcamentos")).status_code, 302)
        c = WebClient(enforce_csrf_checks=True)
        c.force_login(self.user)
        self.assertEqual(
            c.post(
                reverse("pedido_acao", args=[p.pk]),
                {"acao": "EM_PRODUCAO", "versao": 1},
            ).status_code,
            403,
        )

    def test_previsao_entrega_e_observacoes(self):
        p = self.pedido()
        data = timezone.localdate() + timedelta(days=2)
        p = alterar_pedido(
            p.pk,
            {
                "versao": p.versao,
                "previsao_entrega": data,
                "observacoes": "Entregar à tarde",
            },
            self.user,
        )
        self.assertEqual(p.previsao_entrega, data)
        self.assertEqual(p.observacoes, "Entregar à tarde")

    def test_validade_vencida(self):
        self.dados["validade"] = timezone.localdate() - timedelta(days=1)
        with self.assertRaises(ValidationError):
            self.criar()

    def test_aprovacao_invalida(self):
        o = self.criar()
        with self.assertRaises(ValidationError):
            mudar_orcamento(o.pk, "aprovar", o.versao, self.user)

    def test_rejeicao(self):
        o = self.criar()
        o = mudar_orcamento(o.pk, "emitir", o.versao, self.user)
        o = mudar_orcamento(o.pk, "rejeitar", o.versao, self.user)
        self.assertEqual(o.status, "REJEITADO")
        with self.assertRaises(ValidationError):
            converter_em_pedido(o.pk, o.versao, self.user)

    def test_conversao_falhou_preserva_orcamento(self):
        o = self.aprovado()
        with patch.object(
            ItemPedido.objects, "create", side_effect=RuntimeError("Falha simulada")
        ):
            with self.assertRaises(RuntimeError):
                converter_em_pedido(o.pk, o.versao, self.user)
        self.assertFalse(Pedido.objects.exists())
        self.assertEqual(Orcamento.objects.get(pk=o.pk).status, "APROVADO")
        self.assertEqual(o.itens.count(), 1)

    def test_acao_ausente_nao_apaga_observacoes(self):
        p = self.pedido()
        self.client.post(reverse("pedido_acao", args=[p.pk]), {"versao": p.versao})
        p.refresh_from_db()
        self.assertEqual(p.observacoes, "Teste")
        self.assertEqual(p.status, "ABERTO")

    def test_dados_pedido_com_aba_antiga(self):
        p = self.pedido()
        with self.assertRaises(ValidationError):
            alterar_pedido(p.pk, {"versao": 0}, self.user, "EM_PRODUCAO")

    def test_orcamento_com_pedido_nao_cancela(self):
        p = self.pedido()
        o = p.orcamento
        with self.assertRaises(ValidationError):
            mudar_orcamento(o.pk, "cancelar", o.versao, self.user)

    def test_importacao_nao_reativa_tabela_desativada_apos_analise(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from django.test import override_settings
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from .management.commands import importar_precos as comando

        tabela = TabelaPreco.objects.create(nome=comando.NOME_TABELA)
        with TemporaryDirectory() as pasta:
            dados = Path(pasta) / "dados_importacao"
            dados.mkdir()
            (dados / "precos_originais.csv").write_text(
                "CT;Chapa;Produto;Preço\n28;50,00;;\n", encoding="utf-8"
            )

            def confirmar(*args):
                TabelaPreco.objects.filter(pk=tabela.pk).update(ativa=False)
                return "CONFIRMAR"

            with override_settings(BASE_DIR=Path(pasta)), patch(
                "builtins.input", side_effect=confirmar
            ), patch.object(
                comando, "criar_backup", return_value=Path(pasta) / "backup.sqlite3"
            ):
                from io import StringIO

                with self.assertRaises(CommandError):
                    call_command("importar_precos", aplicar=True, stdout=StringIO())
        tabela.refresh_from_db()
        self.assertFalse(tabela.ativa)
        self.assertFalse(tabela.materiais.exists())

    def test_formulario_ignora_linha_extra_vazia(self):
        dados = self.post_dados()
        dados.update(
            {
                "itens-TOTAL_FORMS": "2",
                "itens-1-material": "",
                "itens-1-quantidade": "1",
                "itens-1-preco_unitario": "",
            }
        )
        resposta = self.client.post(reverse("orcamento_novo"), dados)
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(Orcamento.objects.get().itens.count(), 1)

    def test_fluxo_completo_por_http(self):
        self.client.post(reverse("orcamento_novo"), self.post_dados())
        objeto = Orcamento.objects.get()
        for acao in ["emitir", "aprovar", "converter"]:
            resposta = self.client.post(
                reverse("orcamento_acao", args=[objeto.pk]),
                {"acao": acao, "versao": objeto.versao},
            )
            self.assertEqual(resposta.status_code, 302)
            objeto.refresh_from_db()
        pedido = Pedido.objects.get()
        resposta = self.client.post(reverse("producao"), {
            "pedido": pedido.pk, "instrucoes": "Conferir medida antes do corte.",
        })
        self.assertEqual(resposta.status_code, 302)
        ordem = OrdemProducao.objects.get(pedido=pedido)
        ordem_pagina = self.client.get(reverse("ordem_detalhe", args=[ordem.pk]))
        self.assertContains(ordem_pagina, "Imprimir ordem")

        resposta = self.client.post(reverse("estoque"), {
            "identificacao": "Bobina de teste", "tipo": "BOBINA", "material": self.metro.pk,
        })
        self.assertEqual(resposta.status_code, 302)
        peca = PecaEstoque.objects.get()
        estoque_url = reverse("estoque_detalhe", args=[peca.pk])
        for tipo, quantidade in [("ENTRADA", "10,000"), ("SAIDA", "2,500")]:
            self.assertEqual(self.client.post(estoque_url, {
                "tipo": tipo, "quantidade": quantidade,
            }).status_code, 302)
        self.assertEqual(peca.saldo(), Decimal("7.500"))

        for acao in ["EM_PRODUCAO", "PRONTO", "ENTREGUE"]:
            resposta = self.client.post(
                reverse("pedido_acao", args=[pedido.pk]),
                {"acao": acao, "versao": pedido.versao},
            )
            self.assertEqual(resposta.status_code, 302)
            pedido.refresh_from_db()
        self.assertEqual(pedido.status, "ENTREGUE")
        self.assertContains(
            self.client.get(reverse("pedido_detalhe", args=[pedido.pk])), "24,46"
        )
        financeiro_url = reverse("financeiro_detalhe", args=[pedido.pk])
        resposta = self.client.post(financeiro_url, {
            "forma": "PIX", "valor": "24,46", "recebido_em": timezone.localdate(),
        })
        self.assertEqual(resposta.status_code, 302)
        pagamento = pedido.pagamentos.get()
        self.assertEqual(self.client.get(financeiro_url).context["saldo"], Decimal("0.00"))

        for acao, esperado in [("excluir", True), ("restaurar", False)]:
            url = reverse("lixeira_acao", args=["recebimentos", pagamento.pk, acao])
            self.assertEqual(self.client.post(url).status_code, 302)
            pagamento.refresh_from_db()
            self.assertEqual(pagamento.na_lixeira, esperado)
        historico = self.client.get(reverse("historico_cliente", args=[self.cliente.pk]))
        self.assertContains(historico, str(pedido))

    def test_desconto_percentual_arredonda_com_frete_em_branco_e_fica_no_rascunho(self):
        dados = self.post_dados()
        dados.update({
            "frete": "", "itens-0-quantidade": "1",
            "itens-0-preco_unitario": "113,21",
        })
        resposta = self.client.post(reverse("orcamento_novo"), dados, follow=True)
        self.assertContains(resposta, "Orçamento sem frete")
        objeto = Orcamento.objects.get()
        self.assertEqual(objeto.frete, Decimal("0.00"))
        self.assertEqual(objeto.desconto_percentual, Decimal("25.00"))
        self.assertEqual(objeto.desconto, Decimal("28.30"))
        self.assertEqual(objeto.total, Decimal("84.91"))
        resposta = self.client.get(reverse("orcamento_editar", args=[objeto.pk]))
        self.assertEqual(resposta.context["form"]["desconto_percentual"].value(), Decimal("25.00"))

    def test_formulario_rejeita_desconto_acima_de_cem_por_cento(self):
        dados = self.post_dados()
        dados["desconto_percentual"] = "100,01"
        resposta = self.client.post(reverse("orcamento_novo"), dados)
        self.assertIn("desconto_percentual", resposta.context["form"].errors)
        self.assertFalse(Orcamento.objects.exists())

    def test_rascunho_antigo_preserva_desconto_em_reais_ate_editar_percentual(self):
        objeto = self.criar()
        dados = self.post_dados()
        dados.update({
            "versao": str(objeto.versao), "desconto_percentual": "",
        })
        url = reverse("orcamento_editar", args=[objeto.pk])
        self.assertEqual(self.client.post(url, dados).status_code, 302)
        objeto.refresh_from_db()
        self.assertEqual(objeto.desconto, Decimal("1.00"))
        self.assertIsNone(objeto.desconto_percentual)
        dados.update({"versao": str(objeto.versao), "desconto_percentual": "0"})
        self.assertEqual(self.client.post(url, dados).status_code, 302)
        objeto.refresh_from_db()
        self.assertEqual(objeto.desconto, Decimal("0.00"))
        self.assertEqual(objeto.desconto_percentual, Decimal("0.00"))

    def test_formulario_antigo_com_desconto_em_reais_pede_reabrir_tela(self):
        dados = self.post_dados()
        dados.pop("desconto_percentual")
        dados["desconto"] = "6,49"
        resposta = self.client.post(reverse("orcamento_novo"), dados)
        self.assertContains(resposta, "Reabra a tela e informe o desconto em porcentagem.")
        self.assertFalse(Orcamento.objects.exists())
