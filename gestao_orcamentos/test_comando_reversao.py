from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .models import (
    TabelaPreco,
    MaterialPreco,
    HistoricoPreco,
    ImportacaoPreco,
    ItemImportacaoPreco,
)
from .services import atualizar_preco, reverter_importacao


# Local em que o comando utiliza as funções.
MODULO_COMANDO = (
    "gestao_orcamentos.management.commands."
    "reverter_importacao_precos"
)


# ==========================================
# TESTES DO COMANDO DE REVERSÃO
# ==========================================

class TesteComandoReversao(TestCase):

    def setUp(self):
        self.tabela = TabelaPreco.objects.create(
            nome="Tabela Teste Comando Reversao"
        )

        self.importacao = ImportacaoPreco.objects.create(
            nome_arquivo="teste_comando.csv",
            status="PENDENTE",
            quantidade_materiais=2,
            backup_arquivo="backup_original.sqlite3",
            observacoes="Observação original.",
        )

        # Material existente antes da importação.
        self.material = MaterialPreco.objects.create(
            tabela=self.tabela,
            nome="Material existente",
            ct="20",
            unidade="METRO",
            preco_atual=Decimal("40.00"),
        )

        atualizar_preco(
            self.material.id,
            Decimal("50.00"),
            importacao=self.importacao,
        )

        ItemImportacaoPreco.objects.create(
            importacao=self.importacao,
            material=self.material,
            criado_na_importacao=False,
            preco_anterior=Decimal("40.00"),
            preco_novo=Decimal("50.00"),
        )

        # Material criado pela importação.
        self.material_novo = MaterialPreco.objects.create(
            tabela=self.tabela,
            nome="Material novo",
            ct="22",
            unidade="METRO",
            preco_atual=Decimal("70.00"),
        )

        ItemImportacaoPreco.objects.create(
            importacao=self.importacao,
            material=self.material_novo,
            criado_na_importacao=True,
            preco_anterior=None,
            preco_novo=Decimal("70.00"),
        )

        self.importacao.status = "CONCLUIDA"
        self.importacao.save(update_fields=["status"])

    def executar_comando(self, aplicar=False):
        saida = StringIO()
        argumentos = [
            "reverter_importacao_precos",
            self.importacao.id,
        ]

        if aplicar:
            argumentos.append("--aplicar")

        call_command(*argumentos, stdout=saida)

        return saida.getvalue()

    def conferir_estado_original(self):
        self.material.refresh_from_db()
        self.material_novo.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            self.material.preco_atual,
            Decimal("50.00"),
        )
        self.assertTrue(self.material.ativo)

        self.assertEqual(
            self.material_novo.preco_atual,
            Decimal("70.00"),
        )
        self.assertTrue(self.material_novo.ativo)

        self.assertEqual(
            self.importacao.status,
            "CONCLUIDA",
        )
        self.assertEqual(
            self.importacao.backup_arquivo,
            "backup_original.sqlite3",
        )
        self.assertEqual(
            self.importacao.observacoes,
            "Observação original.",
        )

        self.assertEqual(
            HistoricoPreco.objects.count(), 1
        )
        self.assertEqual(
            ItemImportacaoPreco.objects.count(), 2
        )
        self.assertEqual(
            MaterialPreco.objects.count(), 2
        )

    # ==================================
    # 1. ANÁLISE NÃO EXECUTA A REVERSÃO
    # ==================================

    def test_analise_nao_confirma_nao_cria_backup_e_nao_altera(self):
        with patch(
            "builtins.input"
        ) as confirmar, patch(
            f"{MODULO_COMANDO}.criar_backup"
        ) as backup, patch(
            f"{MODULO_COMANDO}.reverter_importacao"
        ) as executar:
            saida = self.executar_comando()

        confirmar.assert_not_called()
        backup.assert_not_called()
        executar.assert_not_called()

        self.assertIn(
            "Nenhum conflito de preço detectado",
            saida,
        )
        self.assertIn(
            "A reversão ainda não foi executada",
            saida,
        )

        self.conferir_estado_original()

    # ==================================
    # 2. CANCELAMENTO
    # ==================================

    def test_cancelamento_nao_cria_backup_nem_altera_dados(self):
        with patch(
            "builtins.input",
            return_value="CANCELAR",
        ), patch(
            f"{MODULO_COMANDO}.criar_backup"
        ) as backup, patch(
            f"{MODULO_COMANDO}.reverter_importacao"
        ) as executar:
            saida = self.executar_comando(aplicar=True)

        backup.assert_not_called()
        executar.assert_not_called()

        self.assertIn("Reversão cancelada", saida)
        self.conferir_estado_original()

    # ==================================
    # 3. CONFIRMAÇÃO COM ID INCORRETO
    # ==================================

    def test_confirmacao_com_outro_id_cancela(self):
        outro_id = self.importacao.id + 1000

        with patch(
            "builtins.input",
            return_value=f"REVERTER {outro_id}",
        ), patch(
            f"{MODULO_COMANDO}.criar_backup"
        ) as backup, patch(
            f"{MODULO_COMANDO}.reverter_importacao"
        ) as executar:
            saida = self.executar_comando(aplicar=True)

        backup.assert_not_called()
        executar.assert_not_called()

        self.assertIn("Reversão cancelada", saida)
        self.conferir_estado_original()

    # ==================================
    # 4. FALHA NA LEITURA DA CONFIRMAÇÃO
    # ==================================

    def test_falha_na_leitura_da_confirmacao_nao_altera_dados(self):
        with patch(
            "builtins.input",
            side_effect=EOFError,
        ), patch(
            f"{MODULO_COMANDO}.criar_backup"
        ) as backup, patch(
            f"{MODULO_COMANDO}.reverter_importacao"
        ) as executar:
            with self.assertRaisesMessage(
                CommandError,
                "Não foi possível ler a confirmação",
            ):
                self.executar_comando(aplicar=True)

        backup.assert_not_called()
        executar.assert_not_called()

        self.conferir_estado_original()

    # ==================================
    # 5. FALHA NO BACKUP
    # ==================================

    def test_falha_no_backup_impede_reversao(self):
        with patch(
            "builtins.input",
            return_value=f"REVERTER {self.importacao.id}",
        ), patch(
            f"{MODULO_COMANDO}.criar_backup",
            side_effect=CommandError(
                "Falha simulada no backup."
            ),
        ) as backup, patch(
            f"{MODULO_COMANDO}.reverter_importacao"
        ) as executar:
            with self.assertRaisesMessage(
                CommandError,
                "Falha simulada no backup",
            ):
                self.executar_comando(aplicar=True)

        backup.assert_called_once_with()
        executar.assert_not_called()

        self.conferir_estado_original()

    # ==================================
    # 6. CONFLITO ANTES DA CONFIRMAÇÃO
    # ==================================

    def test_conflito_bloqueia_antes_da_confirmacao_e_backup(self):
        atualizar_preco(
            self.material.id,
            Decimal("65.00"),
        )

        with patch(
            "builtins.input"
        ) as confirmar, patch(
            f"{MODULO_COMANDO}.criar_backup"
        ) as backup, patch(
            f"{MODULO_COMANDO}.reverter_importacao"
        ) as executar:
            with self.assertRaisesMessage(
                CommandError,
                "existem conflitos",
            ):
                self.executar_comando(aplicar=True)

        confirmar.assert_not_called()
        backup.assert_not_called()
        executar.assert_not_called()

        self.material.refresh_from_db()
        self.material_novo.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            self.material.preco_atual,
            Decimal("65.00"),
        )
        self.assertTrue(self.material_novo.ativo)
        self.assertEqual(
            self.importacao.status,
            "CONCLUIDA",
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 2
        )

    # ==================================
    # 7. EXECUÇÃO CONFIRMADA
    # ==================================

    def test_confirmacao_cria_backup_antes_e_executa_reversao(self):
        eventos = []

        def criar_backup_teste():
            # Confere que ainda não ocorreu reversão.
            self.conferir_estado_original()
            eventos.append("backup")
            return "backup_reversao_teste.sqlite3"

        def executar_reversao_teste(*args, **kwargs):
            self.assertEqual(eventos, ["backup"])
            eventos.append("reversao")

            # Executa a função real no banco de testes.
            return reverter_importacao(*args, **kwargs)

        with patch(
            "builtins.input",
            return_value=f"REVERTER {self.importacao.id}",
        ) as confirmar, patch(
            f"{MODULO_COMANDO}.criar_backup",
            side_effect=criar_backup_teste,
        ) as backup, patch(
            f"{MODULO_COMANDO}.reverter_importacao",
            side_effect=executar_reversao_teste,
        ) as executar:
            saida = self.executar_comando(aplicar=True)

        confirmar.assert_called_once()
        self.assertIn(
            f"REVERTER {self.importacao.id}",
            confirmar.call_args.args[0],
        )

        backup.assert_called_once_with()
        executar.assert_called_once_with(
            importacao_id=self.importacao.id
        )

        self.assertEqual(
            eventos,
            ["backup", "reversao"],
        )

        self.material.refresh_from_db()
        self.material_novo.refresh_from_db()
        self.importacao.refresh_from_db()

        self.assertEqual(
            self.material.preco_atual,
            Decimal("40.00"),
        )
        self.assertTrue(self.material.ativo)

        self.assertFalse(self.material_novo.ativo)
        self.assertEqual(
            self.material_novo.preco_atual,
            Decimal("70.00"),
        )

        self.assertEqual(
            self.importacao.status,
            "REVERTIDA",
        )

        # Preserva o caminho do backup da importação.
        self.assertEqual(
            self.importacao.backup_arquivo,
            "backup_original.sqlite3",
        )

        # Registra separadamente o backup da reversão.
        self.assertIn(
            "Backup anterior à reversão: "
            "backup_reversao_teste.sqlite3.",
            self.importacao.observacoes,
        )
        self.assertIn(
            "Observação original.",
            self.importacao.observacoes,
        )

        self.assertEqual(
            HistoricoPreco.objects.count(), 2
        )
        self.assertEqual(
            ItemImportacaoPreco.objects.count(), 2
        )

        self.assertIn(
            "Reversão concluída com sucesso",
            saida,
        )
        self.assertIn("Preços restaurados: 1", saida)
        self.assertIn("Materiais desativados: 1", saida)

    # ==================================
    # 8. NOVO CONFLITO APÓS A ANÁLISE
    # ==================================

    def test_revalida_conflito_surgido_durante_confirmacao(self):
        def confirmar_com_alteracao(_mensagem):
            # Simula uma alteração ocorrida depois da análise.
            atualizar_preco(
                self.material.id,
                Decimal("65.00"),
            )

            return f"REVERTER {self.importacao.id}"

        with patch(
            "builtins.input",
            side_effect=confirmar_com_alteracao,
        ), patch(
            f"{MODULO_COMANDO}.criar_backup",
            return_value="backup_conflito.sqlite3",
        ) as backup:
            with self.assertRaisesMessage(
                CommandError,
                "Reversão não concluída",
            ) as contexto:
                self.executar_comando(aplicar=True)

        backup.assert_called_once_with()

        self.assertIn(
            "backup_conflito.sqlite3",
            str(contexto.exception),
        )

        self.material.refresh_from_db()
        self.material_novo.refresh_from_db()
        self.importacao.refresh_from_db()

        # Preserva a alteração que causou o conflito.
        self.assertEqual(
            self.material.preco_atual,
            Decimal("65.00"),
        )
        self.assertTrue(self.material_novo.ativo)
        self.assertEqual(
            self.importacao.status,
            "CONCLUIDA",
        )
        self.assertEqual(
            self.importacao.observacoes,
            "Observação original.",
        )
        self.assertEqual(
            HistoricoPreco.objects.count(), 2
        )

    # ==================================
    # 9. ERRO APÓS EXECUTAR A FUNÇÃO
    # ==================================

    def test_falha_no_registro_do_backup_desfaz_reversao(self):
        salvar_original = ImportacaoPreco.save
        etapas = []

        def salvar_com_falha(instancia, *args, **kwargs):
            campos = kwargs.get("update_fields")

            # O comando salva somente observacoes depois
            # de a função de reversão ter terminado.
            if (
                instancia.pk == self.importacao.pk
                and campos == ["observacoes"]
            ):
                material_atual = MaterialPreco.objects.get(
                    pk=self.material.pk
                )
                novo_atual = MaterialPreco.objects.get(
                    pk=self.material_novo.pk
                )
                importacao_atual = ImportacaoPreco.objects.get(
                    pk=self.importacao.pk
                )

                # Confirma que houve alterações antes da falha.
                self.assertEqual(
                    material_atual.preco_atual,
                    Decimal("40.00"),
                )
                self.assertFalse(novo_atual.ativo)
                self.assertEqual(
                    importacao_atual.status,
                    "REVERTIDA",
                )

                etapas.append("falha_apos_reversao")

                raise RuntimeError(
                    "Falha simulada ao registrar o backup"
                )

            return salvar_original(
                instancia,
                *args,
                **kwargs,
            )

        with patch(
            "builtins.input",
            return_value=f"REVERTER {self.importacao.id}",
        ), patch(
            f"{MODULO_COMANDO}.criar_backup",
            return_value="backup_preservado.sqlite3",
        ), patch.object(
            ImportacaoPreco,
            "save",
            new=salvar_com_falha,
        ):
            with self.assertRaisesMessage(
                CommandError,
                "Falha simulada ao registrar o backup",
            ) as contexto:
                self.executar_comando(aplicar=True)

        self.assertEqual(
            etapas,
            ["falha_apos_reversao"],
        )
        self.assertIn(
            "backup_preservado.sqlite3",
            str(contexto.exception),
        )

        # Preço, ativação, histórico e status devem voltar.
        self.conferir_estado_original()
