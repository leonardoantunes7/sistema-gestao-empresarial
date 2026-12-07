"""Testes adicionais: não substitua seu tests.py existente por este arquivo."""
from decimal import Decimal
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from .models import TabelaPreco, MaterialPreco, ImportacaoPreco, ItemImportacaoPreco, HistoricoPreco
from . import views_importacao as modulo


class TesteConfirmacaoImportacao(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username='teste_importacao', password='senha-teste-123')
        self.client.force_login(self.usuario)
        self.url = reverse('importar_precos')
        self.pasta = TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.backup = patch.object(modulo, '_backup_sqlite', return_value=Path(self.pasta.name) / 'backup.sqlite3')
        self.mock_backup = self.backup.start()
        self.addCleanup(self.backup.stop)

    def previa(self, conteudo=None):
        arquivo = SimpleUploadedFile('precos.csv', conteudo or b'CT;Chapa;Produto;Pre\xc3\xa7o\n28;50,00;Parafuso;2,00\n', content_type='text/csv')
        return self.client.post(self.url, {'arquivo': arquivo})

    def confirmar(self, token, **extra):
        return self.client.post(self.url, {'acao': 'confirmar', 'token': token, 'confirmacao': 'CONFIRMAR', **extra})

    def material(self, preco='40.00', **campos):
        tabela, _ = TabelaPreco.objects.get_or_create(nome=modulo.NOME_TABELA)
        return MaterialPreco.objects.create(tabela=tabela, nome='Chapa', ct='28', unidade='METRO', preco_atual=preco, **campos)

    def test_previa_nao_grava(self):
        resposta = self.previa()
        self.assertEqual(resposta.status_code, 200)
        self.assertTrue(resposta.context['token'])
        self.assertEqual(MaterialPreco.objects.count(), 0)
        self.assertEqual(ImportacaoPreco.objects.count(), 0)
        self.mock_backup.assert_not_called()

    def test_novos_e_resultado(self):
        resposta = self.confirmar(self.previa().context['token'])
        self.assertEqual(resposta.status_code, 302)
        importacao = ImportacaoPreco.objects.get()
        self.assertEqual(importacao.status, 'CONCLUIDA')
        self.assertEqual(importacao.realizada_por, self.usuario)
        self.assertEqual(importacao.itens.count(), 2)
        self.assertEqual(MaterialPreco.objects.count(), 2)
        self.assertEqual(HistoricoPreco.objects.count(), 0)
        self.mock_backup.assert_called_once()
        resultado = self.client.get(self.url)
        self.assertEqual(resultado.context['resultado']['id'], importacao.pk)
        self.assertIsNone(self.client.get(self.url).context['resultado'])

    def test_alteracao_registra_historico_usuario(self):
        material = self.material()
        self.confirmar(self.previa().context['token'])
        material.refresh_from_db()
        self.assertEqual(material.preco_atual, Decimal('50.00'))
        historico = HistoricoPreco.objects.get()
        self.assertEqual(historico.preco_anterior, Decimal('40.00'))
        self.assertEqual(historico.alterado_por, self.usuario)
        self.assertEqual(historico.importacao, ImportacaoPreco.objects.get())
        self.assertEqual(ItemImportacaoPreco.objects.get(material=material).preco_anterior, Decimal('40.00'))

    def test_preco_igual_sem_historico(self):
        self.material('50.00')
        self.confirmar(self.previa().context['token'])
        self.assertFalse(HistoricoPreco.objects.exists())
        self.assertEqual(ItemImportacaoPreco.objects.count(), 2)

    def test_confirmacao_obrigatoria(self):
        resposta = self.confirmar(self.previa().context['token'], confirmacao='')
        self.assertIn('Marque', resposta.context['erro'])
        self.assertFalse(ImportacaoPreco.objects.exists())

    def test_token_alterado(self):
        resposta = self.confirmar(self.previa().context['token'] + 'x')
        self.assertIn('inválida', resposta.context['erro'])
        self.assertFalse(MaterialPreco.objects.exists())

    def test_token_expirado(self):
        token = self.previa().context['token']
        with patch.object(modulo.signing.time, 'time', return_value=time.time() + modulo.VALIDADE_SEGUNDOS + 1):
            resposta = self.confirmar(token)
        self.assertIn('expirou', resposta.context['erro'])
        self.assertFalse(ImportacaoPreco.objects.exists())

    def test_outra_sessao(self):
        token = self.previa().context['token']
        outro = Client()
        outro.force_login(self.usuario)
        resposta = outro.post(self.url, {'acao': 'confirmar', 'token': token, 'confirmacao': 'CONFIRMAR'})
        self.assertIn('sessão', resposta.context['erro'])
        self.assertFalse(ImportacaoPreco.objects.exists())

    def test_preco_mudou_apos_previa(self):
        material = self.material()
        token = self.previa().context['token']
        MaterialPreco.objects.filter(pk=material.pk).update(preco_atual='45.00')
        resposta = self.confirmar(token)
        self.assertIn('mudaram', resposta.context['erro'])
        material.refresh_from_db()
        self.assertEqual(material.preco_atual, Decimal('45.00'))
        self.assertFalse(ImportacaoPreco.objects.exists())
        self.mock_backup.assert_not_called()

    def test_novo_cadastro_apos_previa(self):
        token = self.previa().context['token']
        self.material()
        resposta = self.confirmar(token)
        self.assertIn('mudaram', resposta.context['erro'])
        self.assertFalse(ImportacaoPreco.objects.exists())

    def test_material_inativo(self):
        self.material(ativo=False)
        resposta = self.previa()
        self.assertTrue(resposta.context['previa']['conflitos'])
        self.assertIsNone(resposta.context.get('token'))

    def test_tabela_inativa(self):
        TabelaPreco.objects.create(nome=modulo.NOME_TABELA, ativa=False)
        resposta = self.previa()
        self.assertTrue(resposta.context['previa']['conflitos'])
        self.assertIsNone(resposta.context.get('token'))

    def test_clique_repetido(self):
        token = self.previa().context['token']
        self.confirmar(token)
        resposta = self.confirmar(token)
        self.assertIn('já possui', resposta.context['erro'])
        self.assertEqual(ImportacaoPreco.objects.count(), 1)
        self.assertEqual(ItemImportacaoPreco.objects.count(), 2)
        self.mock_backup.assert_called_once()

    def test_falha_backup_nao_grava(self):
        self.mock_backup.side_effect = OSError('falha simulada')
        token = self.previa().context['token']
        with self.assertLogs(modulo.logger, level='ERROR'):
            resposta = self.confirmar(token)
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(ImportacaoPreco.objects.exists())
        self.assertFalse(MaterialPreco.objects.exists())
        self.assertFalse(TabelaPreco.objects.exists())

    def test_falha_segundo_item_reverte_tudo(self):
        material = self.material()
        token = self.previa().context['token']
        criar = ItemImportacaoPreco.objects.create
        chamadas = []
        def falhar(**dados):
            chamadas.append(dados)
            if len(chamadas) == 2:
                raise RuntimeError('falha simulada no segundo item')
            return criar(**dados)
        with patch.object(ItemImportacaoPreco.objects, 'create', side_effect=falhar):
            with self.assertLogs(modulo.logger, level='ERROR'):
                resposta = self.confirmar(token)
        self.assertEqual(resposta.status_code, 200)
        material.refresh_from_db()
        self.assertEqual(material.preco_atual, Decimal('40.00'))
        self.assertEqual(MaterialPreco.objects.count(), 1)
        self.assertFalse(ImportacaoPreco.objects.exists())
        self.assertFalse(ItemImportacaoPreco.objects.exists())
        self.assertFalse(HistoricoPreco.objects.exists())

    def test_login_obrigatorio(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(self.client.post(self.url, {'acao': 'confirmar'}).status_code, 302)

    def test_csrf_obrigatorio(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.usuario)
        self.assertEqual(cliente.post(self.url, {'acao': 'confirmar'}).status_code, 403)

    def test_unidade_incompativel(self):
        material = self.material()
        material.unidade = 'UNIDADE'
        material.save()
        resposta = self.previa()
        self.assertTrue(resposta.context['previa']['conflitos'])
        self.assertIsNone(resposta.context.get('token'))
