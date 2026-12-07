import hashlib
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .forms import ImportacaoPrecoForm
from .models import (
    TabelaPreco,
    MaterialPreco,
    HistoricoPreco,
    ImportacaoPreco,
    ItemImportacaoPreco,
)


# ==========================================
# TESTES DA PRÉVIA DE IMPORTAÇÃO
# ==========================================

class TestePreviaImportacao(TestCase):

    def setUp(self):
        self.usuario = get_user_model().objects.create_user(
            username="operador_previa",
            password="SenhaTeste123!",
        )

        self.client.force_login(self.usuario)
        self.url = reverse("importar_precos")

        self.conteudo_csv = (
            "CT;Galvanizada;Produto;Preço\n"
            "20;50,00;Parafuso;2,50\n"
        ).encode("utf-8")

    def enviar_csv(self, conteudo=None, nome="precos.csv"):
        if conteudo is None:
            conteudo = self.conteudo_csv

        arquivo = SimpleUploadedFile(
            nome,
            conteudo,
            content_type="text/csv",
        )

        return self.client.post(
            self.url,
            {"arquivo": arquivo},
        )

    def criar_material(
        self,
        preco="40.00",
        unidade="METRO",
        ativo=True,
    ):
        tabela = TabelaPreco.objects.create(
            nome="Tabela Principal"
        )

        return MaterialPreco.objects.create(
            tabela=tabela,
            nome="Galvanizada",
            ct="20",
            unidade=unidade,
            preco_atual=Decimal(preco),
            ativo=ativo,
        )

    def conferir_sem_importacao(self):
        self.assertEqual(
            ImportacaoPreco.objects.count(), 0
        )
        self.assertEqual(
            ItemImportacaoPreco.objects.count(), 0
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 0
        )

    # ==================================
    # ACESSO E MÉTODOS HTTP
    # ==================================

    def test_exige_login_para_abrir_pagina(self):
        self.client.logout()

        resposta = self.client.get(self.url)

        self.assertRedirects(
            resposta,
            f"/?next={self.url}",
            fetch_redirect_response=False,
        )

    def test_exige_login_para_enviar_arquivo(self):
        self.client.logout()

        resposta = self.enviar_csv()

        self.assertRedirects(
            resposta,
            f"/?next={self.url}",
            fetch_redirect_response=False,
        )

        self.assertEqual(
            MaterialPreco.objects.count(), 0
        )
        self.conferir_sem_importacao()

    def test_pagina_abre_sem_gravar_dados(self):
        resposta = self.client.get(self.url)

        self.assertEqual(resposta.status_code, 200)
        self.assertTemplateUsed(
            resposta,
            "gestao_orcamentos/importar_precos.html",
        )
        self.assertIsNone(resposta.context["previa"])

        self.assertEqual(
            MaterialPreco.objects.count(), 0
        )
        self.assertEqual(
            TabelaPreco.objects.count(), 0
        )
        self.conferir_sem_importacao()

    def test_rejeita_metodo_put(self):
        resposta = self.client.put(self.url)

        self.assertEqual(resposta.status_code, 405)
        self.conferir_sem_importacao()

    # ==================================
    # LEITURA E COMPARAÇÃO DOS PREÇOS
    # ==================================

    def test_csv_valido_mostra_novos_sem_cadastrar(self):
        resposta = self.enviar_csv()

        self.assertEqual(resposta.status_code, 200)

        previa = resposta.context["previa"]

        self.assertEqual(
            previa["resumo"],
            {
                "novos": 2,
                "alterados": 0,
                "iguais": 0,
                "total": 2,
            },
        )
        self.assertEqual(previa["conflitos"], [])
        self.assertEqual(
            [item["acao"] for item in previa["itens"]],
            ["NOVO", "NOVO"],
        )
        self.assertEqual(
            previa["itens"][0]["preco_novo"],
            Decimal("50.00"),
        )
        self.assertEqual(
            previa["itens"][1]["unidade"],
            "UNIDADE",
        )

        self.assertEqual(
            MaterialPreco.objects.count(), 0
        )
        self.assertEqual(
            TabelaPreco.objects.count(), 0
        )
        self.conferir_sem_importacao()

    def test_preco_alterado_aparece_sem_ser_gravado(self):
        material = self.criar_material(preco="40.00")

        resposta = self.enviar_csv()
        previa = resposta.context["previa"]

        self.assertEqual(previa["resumo"]["alterados"], 1)
        self.assertEqual(previa["resumo"]["novos"], 1)
        self.assertEqual(
            previa["itens"][0]["acao"],
            "ATUALIZAR",
        )
        self.assertEqual(
            previa["itens"][0]["preco_anterior"],
            Decimal("40.00"),
        )

        material.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("40.00"),
        )
        self.assertEqual(
            MaterialPreco.objects.count(), 1
        )
        self.conferir_sem_importacao()

    def test_preco_igual_aparece_como_manter(self):
        material = self.criar_material(preco="50.00")

        resposta = self.enviar_csv()
        previa = resposta.context["previa"]

        self.assertEqual(previa["resumo"]["iguais"], 1)
        self.assertEqual(
            previa["itens"][0]["acao"],
            "IGUAL",
        )

        material.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("50.00"),
        )
        self.conferir_sem_importacao()

    def test_material_inativo_aparece_como_conflito(self):
        material = self.criar_material(ativo=False)

        resposta = self.enviar_csv()
        previa = resposta.context["previa"]

        self.assertEqual(
            previa["itens"][0]["acao"],
            "CONFLITO",
        )
        self.assertTrue(previa["conflitos"])
        self.assertContains(
            resposta,
            "o cadastro está inativo",
        )

        material.refresh_from_db()

        self.assertFalse(material.ativo)
        self.assertEqual(
            material.preco_atual,
            Decimal("40.00"),
        )
        self.conferir_sem_importacao()

    def test_unidade_diferente_aparece_como_conflito(self):
        material = self.criar_material(
            unidade="UNIDADE"
        )

        resposta = self.enviar_csv()
        previa = resposta.context["previa"]

        self.assertEqual(
            previa["itens"][0]["acao"],
            "CONFLITO",
        )
        self.assertContains(
            resposta,
            "diferente da unidade cadastrada",
        )

        material.refresh_from_db()

        self.assertEqual(material.unidade, "UNIDADE")
        self.conferir_sem_importacao()

    # ==================================
    # VALIDAÇÃO DO ARQUIVO
    # ==================================

    def test_rejeita_arquivo_sem_extensao_csv(self):
        resposta = self.enviar_csv(
            nome="precos.txt"
        )

        self.assertIsNone(resposta.context["previa"])
        self.assertIn(
            "arquivo",
            resposta.context["form"].errors,
        )
        self.assertContains(
            resposta,
            "Selecione um arquivo com extensão .csv.",
        )

        self.conferir_sem_importacao()

    def test_rejeita_arquivo_vazio(self):
        resposta = self.enviar_csv(conteudo=b"")

        self.assertIsNone(resposta.context["previa"])
        self.assertIn(
            "arquivo",
            resposta.context["form"].errors,
        )
        self.conferir_sem_importacao()

    def test_rejeita_arquivo_acima_do_limite(self):
        conteudo = b"x" * (
            ImportacaoPrecoForm.TAMANHO_MAXIMO + 1
        )

        resposta = self.enviar_csv(conteudo=conteudo)

        self.assertIsNone(resposta.context["previa"])
        self.assertContains(
            resposta,
            "O arquivo deve ter no máximo 2 MB.",
        )
        self.conferir_sem_importacao()

    def test_rejeita_cabecalho_invalido(self):
        conteudo = (
            "CT;Galvanizada;Item;Valor\n"
            "20;50,00;Parafuso;2,50\n"
        ).encode("utf-8")

        resposta = self.enviar_csv(conteudo=conteudo)

        self.assertIsNone(resposta.context["previa"])
        self.assertContains(
            resposta,
            "As duas últimas colunas devem ser Produto e Preço.",
        )
        self.conferir_sem_importacao()

    def test_rejeita_preco_negativo(self):
        conteudo = (
            "CT;Galvanizada;Produto;Preço\n"
            "20;-50,00;;\n"
        ).encode("utf-8")

        resposta = self.enviar_csv(conteudo=conteudo)

        self.assertIsNone(resposta.context["previa"])
        self.assertContains(resposta, "Preço inválido")
        self.conferir_sem_importacao()

    def test_rejeita_codificacao_invalida(self):
        resposta = self.enviar_csv(
            conteudo=b"\xff\xfe\xfa"
        )

        self.assertIsNone(resposta.context["previa"])
        self.assertContains(
            resposta,
            "Salve o CSV como UTF-8",
        )
        self.conferir_sem_importacao()

    def test_rejeita_arquivo_ja_importado(self):
        importacao = ImportacaoPreco.objects.create(
            nome_arquivo="precos.csv",
            hash_arquivo=hashlib.sha256(
                self.conteudo_csv
            ).hexdigest(),
            status="CONCLUIDA",
            quantidade_materiais=2,
        )

        resposta = self.enviar_csv()

        self.assertIsNone(resposta.context["previa"])
        self.assertContains(
            resposta,
            "Este arquivo já possui importação concluída.",
        )

        importacao.refresh_from_db()

        self.assertEqual(importacao.status, "CONCLUIDA")
        self.assertEqual(
            ImportacaoPreco.objects.count(), 1
        )
        self.assertEqual(
            ItemImportacaoPreco.objects.count(), 0
        )
        self.assertEqual(
            MaterialPreco.objects.count(), 0
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 0
        )