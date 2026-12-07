from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .forms import ClienteForm, FornecedorForm
from .models import (
    Cliente,
    Fornecedor,
    TabelaPreco,
    MaterialPreco,
    HistoricoPreco,
    ImportacaoPreco,
    ItemImportacaoPreco,
)
from .services import atualizar_preco, reverter_importacao


# ==========================================
# TESTES DE CLIENTES
# ==========================================

class TesteDuplicidadeCliente(TestCase):

    def test_cpf_duplicado(self):
        Cliente.objects.create(
            nome="Cliente Original",
            cpf_cnpj="529.982.247-25",
            telefone="(12) 98765-4321",
        )

        formulario = ClienteForm(data={
            "nome": "Cliente Duplicado",
            "cpf_cnpj": "529.982.247-25",
            "telefone": "(12) 98765-4322",
        })

        self.assertFalse(formulario.is_valid())
        self.assertIn("cpf_cnpj", formulario.errors)

    def test_cpf_duplicado_sem_pontuacao(self):
        Cliente.objects.create(
            nome="Cliente Original",
            cpf_cnpj="529.982.247-25",
            telefone="(12) 98765-4321",
        )

        formulario = ClienteForm(data={
            "nome": "Outro Cliente",
            "cpf_cnpj": "52998224725",
            "telefone": "(12) 98765-4322",
        })

        self.assertFalse(formulario.is_valid())
        self.assertIn("cpf_cnpj", formulario.errors)


# ==========================================
# TESTES DE FORNECEDORES
# ==========================================

class TesteFornecedor(TestCase):

    def dados_fornecedor(self, **alteracoes):
        dados = {
            "nome": "Fornecedor Teste",
            "cpf_cnpj": "12.345.678/0001-95",
            "telefone": "(12) 98765-4321",
        }
        dados.update(alteracoes)
        return dados

    def test_cnpj_valido(self):
        formulario = FornecedorForm(
            data=self.dados_fornecedor()
        )

        self.assertTrue(
            formulario.is_valid(),
            formulario.errors.as_text(),
        )

    def test_cnpj_invalido(self):
        formulario = FornecedorForm(
            data=self.dados_fornecedor(
                cpf_cnpj="11.111.111/1111-11"
            )
        )

        self.assertFalse(formulario.is_valid())
        self.assertIn("cpf_cnpj", formulario.errors)

    def test_cnpj_duplicado_sem_pontuacao(self):
        Fornecedor.objects.create(
            nome="Fornecedor Original",
            cpf_cnpj="12.345.678/0001-95",
            telefone="(12) 98765-4321",
        )

        formulario = FornecedorForm(
            data=self.dados_fornecedor(
                nome="Fornecedor Duplicado",
                cpf_cnpj="12345678000195",
                telefone="(12) 98765-4322",
            )
        )

        self.assertFalse(formulario.is_valid())
        self.assertIn("cpf_cnpj", formulario.errors)

    def test_telefone_duplicado(self):
        Fornecedor.objects.create(
            nome="Fornecedor Original",
            cpf_cnpj="",
            telefone="(12) 98765-4321",
        )

        formulario = FornecedorForm(
            data=self.dados_fornecedor(
                telefone="12987654321"
            )
        )

        self.assertFalse(formulario.is_valid())
        self.assertIn("telefone", formulario.errors)

    def test_edicao_mesmo_telefone(self):
        fornecedor = Fornecedor.objects.create(
            nome="Fornecedor Original",
            cpf_cnpj="12.345.678/0001-95",
            telefone="(12) 98765-4321",
        )

        formulario = FornecedorForm(
            data=self.dados_fornecedor(
                nome="Fornecedor Atualizado"
            ),
            instance=fornecedor,
        )

        self.assertTrue(
            formulario.is_valid(),
            formulario.errors.as_text(),
        )

        fornecedor_atualizado = formulario.save()

        self.assertEqual(
            fornecedor_atualizado.nome,
            "Fornecedor Atualizado",
        )

    def test_fornecedor_inativo_nao_bloqueia(self):
        Fornecedor.objects.create(
            nome="Fornecedor Inativo",
            cpf_cnpj="12.345.678/0001-95",
            telefone="(12) 98765-4321",
            ativo=False,
        )

        formulario = FornecedorForm(
            data=self.dados_fornecedor(
                nome="Novo Fornecedor Ativo"
            )
        )

        self.assertTrue(
            formulario.is_valid(),
            formulario.errors.as_text(),
        )


# ==========================================
# TESTES DE HISTÓRICO DE PREÇOS
# ==========================================

class TesteHistoricoPreco(TestCase):

    def setUp(self):
        self.tabela = TabelaPreco.objects.create(
            nome="Tabela Principal"
        )

        self.material = MaterialPreco.objects.create(
            tabela=self.tabela,
            nome="PT/BR 28",
            ct="20",
            unidade="METRO",
            preco_atual=Decimal("15.77"),
        )

        self.usuario = get_user_model().objects.create_user(
            username="teste_precos",
            password="SenhaTeste123!",
        )

    def test_atualizacao_registra_historico(self):
        atualizar_preco(
            self.material.id,
            Decimal("18.50"),
            self.usuario,
        )

        self.material.refresh_from_db()

        self.assertEqual(
            self.material.preco_atual,
            Decimal("18.50"),
        )

        historico = HistoricoPreco.objects.get(
            material=self.material
        )

        self.assertEqual(
            historico.preco_anterior,
            Decimal("15.77"),
        )
        self.assertEqual(
            historico.preco_novo,
            Decimal("18.50"),
        )
        self.assertEqual(
            historico.alterado_por,
            self.usuario,
        )

    def test_preco_igual_nao_cria_historico(self):
        atualizar_preco(
            self.material.id,
            Decimal("15.77"),
            self.usuario,
        )

        self.assertEqual(
            HistoricoPreco.objects.count(), 0
        )

    def test_preco_negativo_e_rejeitado(self):
        with self.assertRaises(ValidationError):
            atualizar_preco(
                self.material.id,
                Decimal("-5.00"),
                self.usuario,
            )

        self.material.refresh_from_db()

        self.assertEqual(
            self.material.preco_atual,
            Decimal("15.77"),
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 0
        )

    def test_preco_com_tres_casas_e_rejeitado(self):
        with self.assertRaises(ValidationError):
            atualizar_preco(
                self.material.id,
                Decimal("18.555"),
                self.usuario,
            )

        self.material.refresh_from_db()

        self.assertEqual(
            self.material.preco_atual,
            Decimal("15.77"),
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 0
        )

    def test_preco_invalido_preserva_historico(self):
        atualizar_preco(
            self.material.id,
            Decimal("18.50"),
            self.usuario,
        )

        with self.assertRaises(ValidationError):
            atualizar_preco(
                self.material.id,
                Decimal("-10.00"),
                self.usuario,
            )

        self.material.refresh_from_db()

        self.assertEqual(
            self.material.preco_atual,
            Decimal("18.50"),
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 1
        )

    def test_recuperacao_preco_anterior(self):
        atualizar_preco(
            self.material.id,
            Decimal("18.50"),
            self.usuario,
        )

        historico = HistoricoPreco.objects.get(
            material=self.material
        )

        atualizar_preco(
            self.material.id,
            historico.preco_anterior,
            self.usuario,
        )

        self.material.refresh_from_db()

        self.assertEqual(
            self.material.preco_atual,
            Decimal("15.77"),
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 2
        )


# ==========================================
# TESTES DE IMPORTAÇÃO DE PREÇOS
# ==========================================

class TesteImportacaoPreco(TestCase):

    def dados_importacao(self):
        return (
            ["Galvanizada"],
            [{
                "nome": "Galvanizada",
                "ct": "20",
                "unidade": "METRO",
                "preco": Decimal("50.00"),
            }],
        )

    def executar_importacao(
        self,
        aplicar=False,
        resposta="CONFIRMAR",
    ):
        saida = StringIO()

        with patch(
            "gestao_orcamentos.management.commands."
            "importar_precos.ler_precos",
            return_value=self.dados_importacao(),
        ), patch(
            "pathlib.Path.is_file",
            return_value=True,
        ), patch(
            "pathlib.Path.read_bytes",
            return_value=b"arquivo_teste",
        ), patch(
            "gestao_orcamentos.management.commands."
            "importar_precos.criar_backup",
            return_value="backup_teste.sqlite3",
        ), patch(
            "builtins.input",
            return_value=resposta,
        ):
            argumentos = ["importar_precos"]

            if aplicar:
                argumentos.append("--aplicar")

            call_command(*argumentos, stdout=saida)

        return saida.getvalue()

    def test_simulacao_nao_grava_dados(self):
        saida = self.executar_importacao()

        self.assertEqual(
            ImportacaoPreco.objects.count(), 0
        )
        self.assertEqual(
            ItemImportacaoPreco.objects.count(), 0
        )
        self.assertEqual(
            MaterialPreco.objects.count(), 0
        )
        self.assertIn(
            "Nenhum dado foi importado",
            saida,
        )

    def test_importacao_cria_material_novo(self):
        self.executar_importacao(aplicar=True)

        material = MaterialPreco.objects.get(
            nome="Galvanizada",
            ct="20",
        )

        self.assertEqual(
            material.preco_atual,
            Decimal("50.00"),
        )
        self.assertEqual(
            ImportacaoPreco.objects.count(), 1
        )
        self.assertEqual(
            ItemImportacaoPreco.objects.count(), 1
        )

        item = ItemImportacaoPreco.objects.get()

        self.assertTrue(item.criado_na_importacao)
        self.assertIsNone(item.preco_anterior)
        self.assertEqual(
            item.preco_novo,
            Decimal("50.00"),
        )

    def test_importacao_atualiza_preco_existente(self):
        tabela = TabelaPreco.objects.create(
            nome="Tabela Principal"
        )

        material = MaterialPreco.objects.create(
            tabela=tabela,
            nome="Galvanizada",
            ct="20",
            unidade="METRO",
            preco_atual=Decimal("40.00"),
        )

        self.executar_importacao(aplicar=True)
        material.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("50.00"),
        )

        historico = HistoricoPreco.objects.get(
            material=material
        )

        self.assertEqual(
            historico.preco_anterior,
            Decimal("40.00"),
        )
        self.assertEqual(
            historico.preco_novo,
            Decimal("50.00"),
        )

        item = ItemImportacaoPreco.objects.get(
            material=material
        )

        self.assertFalse(item.criado_na_importacao)
        self.assertEqual(
            item.preco_anterior,
            Decimal("40.00"),
        )
        self.assertEqual(
            item.preco_novo,
            Decimal("50.00"),
        )

    def test_importacao_preco_igual(self):
        tabela = TabelaPreco.objects.create(
            nome="Tabela Principal"
        )

        material = MaterialPreco.objects.create(
            tabela=tabela,
            nome="Galvanizada",
            ct="20",
            unidade="METRO",
            preco_atual=Decimal("50.00"),
        )

        self.executar_importacao(aplicar=True)

        self.assertEqual(
            HistoricoPreco.objects.count(), 0
        )

        item = ItemImportacaoPreco.objects.get(
            material=material
        )

        self.assertFalse(item.criado_na_importacao)
        self.assertEqual(
            item.preco_anterior,
            Decimal("50.00"),
        )
        self.assertEqual(
            item.preco_novo,
            Decimal("50.00"),
        )

    def test_cancelamento_nao_grava_dados(self):
        saida = self.executar_importacao(
            aplicar=True,
            resposta="CANCELAR",
        )

        self.assertIn("Importação cancelada", saida)
        self.assertEqual(
            MaterialPreco.objects.count(), 0
        )
        self.assertEqual(
            ImportacaoPreco.objects.count(), 0
        )

    def test_arquivo_duplicado_e_rejeitado(self):
        self.executar_importacao(aplicar=True)

        with self.assertRaises(CommandError):
            self.executar_importacao(aplicar=True)

        self.assertEqual(
            ImportacaoPreco.objects.count(), 1
        )
        self.assertEqual(
            ItemImportacaoPreco.objects.count(), 1
        )


# ==========================================
# TESTES ADICIONAIS DE VALIDAÇÃO
# ==========================================

class TesteValidacaoAdicionalPreco(TestCase):

    def setUp(self):
        self.tabela = TabelaPreco.objects.create(
            nome="Tabela Teste Validacao"
        )

        self.material = MaterialPreco.objects.create(
            tabela=self.tabela,
            nome="Chapa Teste",
            ct="22",
            unidade="METRO",
            preco_atual=Decimal("50.00"),
        )

    def test_preco_texto_invalido(self):
        with self.assertRaises(ValidationError):
            atualizar_preco(
                self.material.id,
                "preco_invalido",
            )

        self.material.refresh_from_db()

        self.assertEqual(
            self.material.preco_atual,
            Decimal("50.00"),
        )
        self.assertEqual(
            HistoricoPreco.objects.filter(
                material=self.material
            ).count(),
            0,
        )


# ==========================================
# CANCELAMENTO DE IMPORTAÇÃO COM ERRO
# ==========================================

class TesteReversaoImportacao(TestCase):

    def test_erro_reverte_toda_importacao(self):
        registros = [
            {
                "nome": "Chapa Teste 1",
                "ct": "20",
                "unidade": "METRO",
                "preco": Decimal("50.00"),
            },
            {
                "nome": "Chapa Teste 2",
                "ct": "22",
                "unidade": "METRO",
                "preco": Decimal("60.00"),
            },
        ]

        with patch(
            "gestao_orcamentos.management.commands."
            "importar_precos.ler_precos",
            return_value=(["Galvanizada"], registros),
        ), patch(
            "pathlib.Path.is_file",
            return_value=True,
        ), patch(
            "pathlib.Path.read_bytes",
            return_value=b"arquivo_teste_reversao",
        ), patch(
            "gestao_orcamentos.management.commands."
            "importar_precos.criar_backup",
            return_value="backup_teste.sqlite3",
        ), patch(
            "builtins.input",
            return_value="CONFIRMAR",
        ), patch(
            "gestao_orcamentos.management.commands."
            "importar_precos.ItemImportacaoPreco.objects.create",
            side_effect=[
                None,
                RuntimeError("Erro simulado no segundo item"),
            ],
        ):
            with self.assertRaises(CommandError):
                call_command(
                    "importar_precos",
                    "--aplicar",
                    stdout=StringIO(),
                )

        self.assertEqual(
            MaterialPreco.objects.count(), 0
        )
        self.assertEqual(
            ImportacaoPreco.objects.count(), 0
        )
        self.assertEqual(
            ItemImportacaoPreco.objects.count(), 0
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 0
        )


# ==========================================
# TESTES DO COMANDO DE ANÁLISE
# ==========================================

class TesteAnaliseReversao(TestCase):

    def criar_cenario(self, nome, ct="20"):
        tabela = TabelaPreco.objects.create(
            nome=f"Tabela {nome}"
        )

        material = MaterialPreco.objects.create(
            tabela=tabela,
            nome="Chapa Galvanizada",
            ct=ct,
            unidade="METRO",
            preco_atual=Decimal("50.00"),
        )

        importacao = ImportacaoPreco.objects.create(
            nome_arquivo=f"{nome}.csv",
            hash_arquivo=f"hash_{nome}",
            status="CONCLUIDA",
            quantidade_materiais=1,
        )

        ItemImportacaoPreco.objects.create(
            importacao=importacao,
            material=material,
            criado_na_importacao=False,
            preco_anterior=Decimal("40.00"),
            preco_novo=Decimal("50.00"),
        )

        return material, importacao

    def executar_analise(self, importacao):
        saida = StringIO()

        call_command(
            "reverter_importacao_precos",
            importacao.id,
            stdout=saida,
        )

        return saida.getvalue()

    def test_importacao_inexistente(self):
        with self.assertRaisesMessage(
            CommandError,
            "Importação não encontrada.",
        ):
            call_command(
                "reverter_importacao_precos",
                999999,
                stdout=StringIO(),
            )

        self.assertEqual(
            ImportacaoPreco.objects.count(), 0
        )
        self.assertEqual(
            ItemImportacaoPreco.objects.count(), 0
        )
        self.assertEqual(
            MaterialPreco.objects.count(), 0
        )

    def test_importacao_pendente_nao_pode_reverter(self):
        importacao = ImportacaoPreco.objects.create(
            nome_arquivo="teste_pendente.csv",
            hash_arquivo="hash_teste_pendente",
            status="PENDENTE",
            quantidade_materiais=1,
        )

        with self.assertRaisesMessage(
            CommandError,
            "Somente importações concluídas podem ser revertidas.",
        ):
            self.executar_analise(importacao)

        importacao.refresh_from_db()

        self.assertEqual(importacao.status, "PENDENTE")
        self.assertEqual(
            ItemImportacaoPreco.objects.count(), 0
        )

    def test_detecta_preco_alterado_apos_importacao(self):
        material, importacao = self.criar_cenario(
            "teste_conflito"
        )

        atualizar_preco(material.id, Decimal("65.00"))

        saida = self.executar_analise(importacao)

        self.assertIn("REVERSÃO BLOQUEADA", saida)

        material.refresh_from_db()
        importacao.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("65.00"),
        )
        self.assertEqual(importacao.status, "CONCLUIDA")

    def test_importacao_concluida_sem_conflitos(self):
        material, importacao = self.criar_cenario(
            "teste_sem_conflitos",
            ct="22",
        )

        saida = self.executar_analise(importacao)

        self.assertIn(
            "Nenhum conflito de preço detectado",
            saida,
        )

        material.refresh_from_db()
        importacao.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("50.00"),
        )
        self.assertEqual(importacao.status, "CONCLUIDA")

    def test_detecta_alteracao_que_voltou_ao_preco_importado(self):
        material, importacao = self.criar_cenario(
            "teste_historico_posterior",
            ct="24",
        )

        atualizar_preco(material.id, Decimal("65.00"))
        atualizar_preco(material.id, Decimal("50.00"))

        saida = self.executar_analise(importacao)

        self.assertIn("REVERSÃO BLOQUEADA", saida)

        material.refresh_from_db()
        importacao.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("50.00"),
        )
        self.assertEqual(importacao.status, "CONCLUIDA")


# ==========================================
# HISTÓRICO DA PRÓPRIA IMPORTAÇÃO
# ==========================================

class TesteHistoricoVinculadoImportacao(TestCase):

    def test_historico_da_importacao_nao_e_conflito(self):
        tabela = TabelaPreco.objects.create(
            nome="Tabela Teste Historico Vinculado"
        )

        material = MaterialPreco.objects.create(
            tabela=tabela,
            nome="Chapa Galvanizada",
            ct="26",
            unidade="METRO",
            preco_atual=Decimal("40.00"),
        )

        importacao = ImportacaoPreco.objects.create(
            nome_arquivo="teste_historico_vinculado.csv",
            status="PENDENTE",
            quantidade_materiais=1,
        )

        atualizar_preco(
            material.id,
            Decimal("50.00"),
            importacao=importacao,
        )

        ItemImportacaoPreco.objects.create(
            importacao=importacao,
            material=material,
            criado_na_importacao=False,
            preco_anterior=Decimal("40.00"),
            preco_novo=Decimal("50.00"),
        )

        importacao.status = "CONCLUIDA"
        importacao.save(update_fields=["status"])

        saida = StringIO()

        call_command(
            "reverter_importacao_precos",
            importacao.id,
            stdout=saida,
        )

        self.assertIn(
            "Nenhum conflito de preço detectado",
            saida.getvalue(),
        )

        material.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("50.00"),
        )


# ==========================================
# NOVOS TESTES DA REVERSÃO REAL
# ==========================================

class TesteReversaoRealImportacao(TestCase):

    def setUp(self):
        self.tabela = TabelaPreco.objects.create(
            nome="Tabela Reversao Real"
        )

        self.usuario = get_user_model().objects.create_user(
            username="operador_reversao",
            password="SenhaTeste123!",
        )

        self.importacao = ImportacaoPreco.objects.create(
            nome_arquivo="reversao_real.csv",
            status="PENDENTE",
            quantidade_materiais=0,
            observacoes="Registro original preservado.",
        )

    def adicionar_material(
        self,
        nome,
        anterior="40.00",
        novo="50.00",
        criado=False,
    ):
        preco_novo = Decimal(novo)

        preco_anterior = (
            None
            if criado
            else Decimal(anterior)
        )

        material = MaterialPreco.objects.create(
            tabela=self.tabela,
            nome=nome,
            ct="20",
            unidade="METRO",
            preco_atual=(
                preco_novo
                if criado
                else preco_anterior
            ),
        )

        if not criado and preco_anterior != preco_novo:
            atualizar_preco(
                material.id,
                preco_novo,
                usuario=self.usuario,
                importacao=self.importacao,
            )

        ItemImportacaoPreco.objects.create(
            importacao=self.importacao,
            material=material,
            criado_na_importacao=criado,
            preco_anterior=preco_anterior,
            preco_novo=preco_novo,
        )

        self.importacao.quantidade_materiais += 1
        self.importacao.save(
            update_fields=["quantidade_materiais"]
        )

        material.refresh_from_db()
        return material

    def concluir_importacao(self):
        self.importacao.status = "CONCLUIDA"
        self.importacao.save(update_fields=["status"])

    def test_restaura_precos_desativa_novos_e_preserva_historico(self):
        alterado = self.adicionar_material("Material alterado")
        novo = self.adicionar_material(
            "Material novo",
            novo="70.00",
            criado=True,
        )
        igual = self.adicionar_material(
            "Material sem alteracao",
            anterior="30.00",
            novo="30.00",
        )

        self.concluir_importacao()

        historico_original = HistoricoPreco.objects.get(
            material=alterado,
            importacao=self.importacao,
        )

        resultado = reverter_importacao(
            self.importacao.id,
            usuario=self.usuario,
        )

        alterado.refresh_from_db()
        novo.refresh_from_db()
        igual.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            alterado.preco_atual,
            Decimal("40.00"),
        )
        self.assertTrue(alterado.ativo)

        self.assertFalse(novo.ativo)
        self.assertEqual(
            novo.preco_atual,
            Decimal("70.00"),
        )

        self.assertTrue(igual.ativo)
        self.assertEqual(
            igual.preco_atual,
            Decimal("30.00"),
        )

        self.assertEqual(
            resultado,
            {
                "importacao_id": self.importacao.id,
                "restaurados": 1,
                "desativados": 1,
                "sem_alteracao": 1,
            },
        )

        self.assertEqual(
            self.importacao.status,
            "REVERTIDA",
        )
        self.assertIn(
            "Registro original preservado.",
            self.importacao.observacoes,
        )
        self.assertIn(
            "Reversão concluída",
            self.importacao.observacoes,
        )

        # O histórico original não pode ser apagado.
        self.assertTrue(
            HistoricoPreco.objects.filter(
                pk=historico_original.pk,
                preco_anterior=Decimal("40.00"),
                preco_novo=Decimal("50.00"),
                importacao=self.importacao,
            ).exists()
        )

        restauracao = HistoricoPreco.objects.get(
            material=alterado,
            importacao__isnull=True,
        )

        self.assertEqual(
            restauracao.preco_anterior,
            Decimal("50.00"),
        )
        self.assertEqual(
            restauracao.preco_novo,
            Decimal("40.00"),
        )
        self.assertEqual(
            restauracao.alterado_por,
            self.usuario,
        )

        self.assertEqual(
            HistoricoPreco.objects.count(), 2
        )
        self.assertEqual(
            MaterialPreco.objects.count(), 3
        )
        self.assertEqual(
            self.importacao.itens.count(), 3
        )

    def test_importacao_inexistente_e_rejeitada(self):
        with self.assertRaisesMessage(
            ValidationError,
            "Importação não encontrada.",
        ):
            reverter_importacao(999999)

    def test_importacao_pendente_e_rejeitada(self):
        material = self.adicionar_material(
            "Material pendente"
        )

        with self.assertRaisesMessage(
            ValidationError,
            "Somente importações concluídas",
        ):
            reverter_importacao(self.importacao.id)

        material.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("50.00"),
        )
        self.assertEqual(
            self.importacao.status,
            "PENDENTE",
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 1
        )

    def test_impede_segunda_reversao(self):
        material = self.adicionar_material(
            "Material reversao unica"
        )
        self.concluir_importacao()

        reverter_importacao(self.importacao.id)

        observacoes = ImportacaoPreco.objects.get(
            pk=self.importacao.id
        ).observacoes

        with self.assertRaisesMessage(
            ValidationError,
            "Somente importações concluídas",
        ):
            reverter_importacao(self.importacao.id)

        material.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("40.00"),
        )
        self.assertEqual(
            self.importacao.status,
            "REVERTIDA",
        )
        self.assertEqual(
            self.importacao.observacoes,
            observacoes,
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 2
        )

    def test_conflito_bloqueia_todos_os_materiais(self):
        primeiro = self.adicionar_material(
            "Material sem conflito"
        )
        segundo = self.adicionar_material(
            "Material com conflito"
        )
        self.concluir_importacao()

        atualizar_preco(
            segundo.id,
            Decimal("65.00"),
        )

        with self.assertRaisesMessage(
            ValidationError,
            "o preço atual não corresponde",
        ):
            reverter_importacao(self.importacao.id)

        primeiro.refresh_from_db()
        segundo.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            primeiro.preco_atual,
            Decimal("50.00"),
        )
        self.assertEqual(
            segundo.preco_atual,
            Decimal("65.00"),
        )
        self.assertEqual(
            self.importacao.status,
            "CONCLUIDA",
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 3
        )

    def test_bloqueia_preco_que_mudou_e_voltou(self):
        material = self.adicionar_material(
            "Material historico posterior"
        )
        self.concluir_importacao()

        atualizar_preco(material.id, Decimal("65.00"))
        atualizar_preco(material.id, Decimal("50.00"))

        with self.assertRaisesMessage(
            ValidationError,
            "há alteração posterior no histórico",
        ):
            reverter_importacao(self.importacao.id)

        material.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("50.00"),
        )
        self.assertEqual(
            self.importacao.status,
            "CONCLUIDA",
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 3
        )

    def test_bloqueia_importacao_posterior_com_preco_igual(self):
        material = self.adicionar_material(
            "Material importado novamente"
        )
        self.concluir_importacao()

        posterior = ImportacaoPreco.objects.create(
            nome_arquivo="importacao_posterior.csv",
            status="CONCLUIDA",
            quantidade_materiais=1,
        )

        ItemImportacaoPreco.objects.create(
            importacao=posterior,
            material=material,
            criado_na_importacao=False,
            preco_anterior=Decimal("50.00"),
            preco_novo=Decimal("50.00"),
        )

        with self.assertRaisesMessage(
            ValidationError,
            "outra importação registrada depois",
        ):
            reverter_importacao(self.importacao.id)

        material.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("50.00"),
        )
        self.assertEqual(
            self.importacao.status,
            "CONCLUIDA",
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 1
        )

    def test_bloqueia_item_sem_preco_anterior(self):
        material = self.adicionar_material(
            "Material sem preco anterior"
        )
        self.concluir_importacao()

        ItemImportacaoPreco.objects.filter(
            importacao=self.importacao,
            material=material,
        ).update(preco_anterior=None)

        with self.assertRaisesMessage(
            ValidationError,
            "preço anterior ausente",
        ):
            reverter_importacao(self.importacao.id)

        material.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            material.preco_atual,
            Decimal("50.00"),
        )
        self.assertEqual(
            self.importacao.status,
            "CONCLUIDA",
        )

    def test_bloqueia_material_novo_ja_inativo(self):
        material = self.adicionar_material(
            "Material novo inativo",
            criado=True,
        )
        self.concluir_importacao()

        material.ativo = False
        material.save(update_fields=["ativo"])

        with self.assertRaisesMessage(
            ValidationError,
            "já está inativo",
        ):
            reverter_importacao(self.importacao.id)

        material.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertFalse(material.ativo)
        self.assertEqual(
            self.importacao.status,
            "CONCLUIDA",
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 0
        )

    def test_erro_desfaz_precos_desativacoes_e_historicos(self):
        # A ordem de criação determina a ordem de processamento.
        novo = self.adicionar_material(
            "Primeiro material novo",
            criado=True,
        )
        primeiro = self.adicionar_material(
            "Segundo material alterado"
        )
        segundo = self.adicionar_material(
            "Terceiro material alterado",
            anterior="60.00",
            novo="80.00",
        )
        self.concluir_importacao()

        historicos_antes = HistoricoPreco.objects.count()
        observacoes_antes = self.importacao.observacoes
        chamadas = []

        def atualizar_com_falha(*args, **kwargs):
            chamadas.append(kwargs["material_id"])

            if len(chamadas) == 2:
                raise RuntimeError(
                    "Falha simulada durante a reversão"
                )

            # A primeira restauração acontece de verdade.
            return atualizar_preco(*args, **kwargs)

        with patch(
            "gestao_orcamentos.services.atualizar_preco",
            side_effect=atualizar_com_falha,
        ):
            with self.assertRaisesMessage(
                RuntimeError,
                "Falha simulada durante a reversão",
            ):
                reverter_importacao(
                    self.importacao.id,
                    usuario=self.usuario,
                )

        novo.refresh_from_db()
        primeiro.refresh_from_db()
        segundo.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            chamadas,
            [primeiro.id, segundo.id],
        )

        # A desativação anterior à falha foi desfeita.
        self.assertTrue(novo.ativo)

        # A restauração anterior à falha também foi desfeita.
        self.assertEqual(
            primeiro.preco_atual,
            Decimal("50.00"),
        )
        self.assertEqual(
            segundo.preco_atual,
            Decimal("80.00"),
        )

        self.assertEqual(
            HistoricoPreco.objects.count(),
            historicos_antes,
        )
        self.assertEqual(
            self.importacao.status,
            "CONCLUIDA",
        )
        self.assertEqual(
            self.importacao.observacoes,
            observacoes_antes,
        )
        self.assertEqual(
            self.importacao.itens.count(), 3
        )